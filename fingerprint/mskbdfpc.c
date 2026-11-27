/* SPDX-License-Identifier: LGPL-2.1-or-later */
#define FP_COMPONENT "mskbdfpc"
#include "drivers_api.h"
#include <gio/gunixsocketaddress.h>

struct _FpiDeviceMskbdfpc {
  FpDevice parent;
};
G_DECLARE_FINAL_TYPE(FpiDeviceMskbdfpc, fpi_device_mskbdfpc, FPI,
                     DEVICE_MSKBDFPC, FpDevice);
G_DEFINE_TYPE(FpiDeviceMskbdfpc, fpi_device_mskbdfpc, FP_TYPE_DEVICE);
enum { STAGES = 10, MAX_TEMPLATE = 1024 * 1024 };
typedef struct {
  GMainContext *context;
  GVariant *reference;
  GVariant *enrolled;
  gboolean match;
} Operation;
typedef struct {
  GTask *task;
  gint stage;
} Progress;

static void operation_free(Operation *op) {
  g_main_context_unref(op->context);
  g_clear_pointer(&op->reference, g_variant_unref);
  g_clear_pointer(&op->enrolled, g_variant_unref);
  g_free(op);
}
static gboolean progress_main(gpointer user) {
  Progress *p = user;
  if (!g_cancellable_is_cancelled(g_task_get_cancellable(p->task)))
    fpi_device_enroll_progress(g_task_get_source_object(p->task), p->stage,
                               NULL, NULL);
  g_object_unref(p->task);
  g_free(p);
  return G_SOURCE_REMOVE;
}
static gboolean read_exact(GInputStream *in, void *p, gsize size,
                           GCancellable *c, GError **error) {
  gsize got = 0;
  if (!g_input_stream_read_all(in, p, size, &got, c, error))
    return FALSE;
  if (got == size)
    return TRUE;
  g_set_error_literal(error, G_IO_ERROR, G_IO_ERROR_CLOSED,
                      "Fingerprint engine closed its connection");
  return FALSE;
}
static void run(GTask *task, gpointer device, gpointer user,
                GCancellable *cancel) {
  Operation *op = user;
  g_autoptr(GError) error = NULL;
  g_autoptr(GSocketClient) client = g_socket_client_new();
  g_socket_client_set_timeout(client, 120);
  g_autoptr(GSocketAddress) address =
      g_unix_socket_address_new("/run/mskbd-fpc/engine.sock");
  g_autoptr(GSocketConnection) conn = g_socket_client_connect(
      client, G_SOCKET_CONNECTABLE(address), cancel, &error);
  if (!conn)
    goto fail;
  GOutputStream *out = g_io_stream_get_output_stream(G_IO_STREAM(conn));
  GInputStream *in = g_io_stream_get_input_stream(G_IO_STREAM(conn));
  const char mode = op->reference ? 'V' : 'E';
  if (!g_output_stream_write_all(out, &mode, 1, NULL, cancel, &error))
    goto fail;
  if (op->reference) {
    gsize n;
    const void *data = g_variant_get_fixed_array(op->reference, &n, 1);
    if (!n || n > MAX_TEMPLATE)
      goto invalid;
    guint32 len = GUINT32_TO_LE((guint32)n);
    if (!g_output_stream_write_all(out, &len, 4, NULL, cancel, &error) ||
        !g_output_stream_write_all(out, data, n, NULL, cancel, &error))
      goto fail;
  }
  gint last = 0;
  for (;;) {
    guint32 value;
    if (!read_exact(in, &value, 4, cancel, &error))
      goto fail;
    value = GUINT32_FROM_LE(value);
    if (mode == 'V') {
      if (value > 1)
        goto invalid;
      op->match = value == 1;
      break;
    }
    if (value > 100)
      goto invalid;
    gint stage = (gint)(value * STAGES / 100);
    if (stage > last && stage < STAGES) {
      Progress *p = g_new0(Progress, 1);
      p->task = g_object_ref(task);
      p->stage = stage;
      g_main_context_invoke_full(op->context, G_PRIORITY_DEFAULT, progress_main,
                                 p, NULL);
      last = stage;
    }
    if (value == 100) {
      guint32 len;
      if (!read_exact(in, &len, 4, cancel, &error))
        goto fail;
      len = GUINT32_FROM_LE(len);
      if (!len || len > MAX_TEMPLATE)
        goto invalid;
      g_autofree guint8 *data = g_malloc(len);
      if (!read_exact(in, data, len, cancel, &error))
        goto fail;
      op->enrolled = g_variant_ref_sink(
          g_variant_new_fixed_array(G_VARIANT_TYPE_BYTE, data, len, 1));
      break;
    }
  }
  g_task_return_boolean(task, TRUE);
  return;
invalid:
  error = fpi_device_error_new(FP_DEVICE_ERROR_DATA_INVALID);
fail:
  g_task_return_error(task, g_steal_pointer(&error));
}
static void complete(GObject *source, GAsyncResult *res, gpointer unused) {
  FpDevice *dev = FP_DEVICE(source);
  Operation *op = g_task_get_task_data(G_TASK(res));
  GError *error = NULL;
  gboolean ok = g_task_propagate_boolean(G_TASK(res), &error);
  if (op->reference) {
    if (ok)
      fpi_device_verify_report(
          dev, op->match ? FPI_MATCH_SUCCESS : FPI_MATCH_FAIL, NULL, NULL);
    fpi_device_verify_complete(dev, error);
  } else {
    FpPrint *print = NULL;
    if (ok) {
      fpi_device_get_enroll_data(dev, &print);
      fpi_print_set_type(print, FPI_PRINT_RAW);
      g_object_set(print, "fpi-data", op->enrolled, NULL);
      g_object_ref(print);
    }
    fpi_device_enroll_complete(dev, print, error);
  }
}
static void start(FpDevice *dev) {
  Operation *op = g_new0(Operation, 1);
  op->context = g_main_context_ref_thread_default();
  if (fpi_device_get_current_action(dev) == FPI_DEVICE_ACTION_VERIFY) {
    FpPrint *print = NULL;
    fpi_device_get_verify_data(dev, &print);
    g_object_get(print, "fpi-data", &op->reference, NULL);
    if (!op->reference ||
        !g_variant_is_of_type(op->reference, G_VARIANT_TYPE("ay"))) {
      operation_free(op);
      fpi_device_verify_complete(
          dev, fpi_device_error_new(FP_DEVICE_ERROR_DATA_INVALID));
      return;
    }
  }
  g_autoptr(GTask) task =
      g_task_new(dev, fpi_device_get_cancellable(dev), complete, NULL);
  g_task_set_task_data(task, op, (GDestroyNotify)operation_free);
  g_task_run_in_thread(task, run);
}
static void open_device(FpDevice *dev) { fpi_device_open_complete(dev, NULL); }
static void close_device(FpDevice *dev) {
  fpi_device_close_complete(dev, NULL);
}
static const FpIdEntry ids[] = {{.virtual_envvar = "FP_MSKBD_FPC"},
                                {.virtual_envvar = NULL}};
static void fpi_device_mskbdfpc_init(FpiDeviceMskbdfpc *self) {}
static void fpi_device_mskbdfpc_class_init(FpiDeviceMskbdfpcClass *klass) {
  FpDeviceClass *dev = FP_DEVICE_CLASS(klass);
  dev->id = "mskbdfpc";
  dev->full_name =
      "Microsoft Modern Keyboard fingerprint reader (Bluetooth, FPC)";
  dev->type = FP_DEVICE_TYPE_VIRTUAL;
  dev->id_table = ids;
  dev->scan_type = FP_SCAN_TYPE_PRESS;
  dev->nr_enroll_stages = STAGES;
  dev->open = open_device;
  dev->close = close_device;
  dev->enroll = start;
  dev->verify = start;
  fpi_device_class_auto_initialize_features(dev);
}
