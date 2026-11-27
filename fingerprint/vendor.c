#include <fcntl.h>
#include <io.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>

typedef uint32_t U;
enum { IMAGE_BYTES = 112 * 88, MAX_TEMPLATE = 1024 * 1024 };
typedef struct {
  int16_t width, height, dpi;
  uint8_t bits, channels, format, pad;
  int16_t count;
  void *pixels;
  U size;
  int16_t extra_size;
  void *extra;
} Image;
static int read_exact(void *dest, size_t size) {
  return fread(dest, 1, size, stdin) == size;
}
static int output(const void *data, size_t size) {
  return fwrite(data, 1, size, stdout) == size && !fflush(stdout);
}
#define LOAD(name, args)                                                       \
  int(*name) args = (void *)GetProcAddress(dll, "FpcBio" #name);               \
  if (!name)                                                                   \
  return 2
int main(void) {
  _setmode(_fileno(stdin), _O_BINARY);
  _setmode(_fileno(stdout), _O_BINARY);
  HMODULE dll = LoadLibraryA("keyboardbluetoothfingerprintengine.dll");
  if (!dll)
    return 1;
  LOAD(GetDefaultParam, (void *, void *));
  LOAD(PreprocessImage, (U, U, U, Image *));
  LOAD(Create, (U *, void *));
  LOAD(EnrolStart, (U));
  LOAD(EnrolAddImage, (U, void *, Image *));
  LOAD(EnrolFinish, (U, U *));
  LOAD(TemplateGetSize, (U, U, size_t *));
  LOAD(TemplateSave, (U, U, void *, size_t));
  LOAD(TemplateLoad, (U, U *, void *, size_t));
  LOAD(IdentifyImage, (U, void *, Image *, U *, int, U *));
  uint8_t description[40] = {112, 0, 88, 0, 3}, params[128] = {0},
          pixels[IMAGE_BYTES];
  U engine = 0, templ = 0, result[1024] = {0}, info[8] = {0}, length = 0;
  Image image = {112, 88, 508, 8, 1, 1, 0, 1, pixels, IMAGE_BYTES, 0, NULL};
  int op = getchar();
  if (GetDefaultParam(params, description) || Create(&engine, params))
    return 3;
  if (op == 'V' || op == 'G') {
    if (!read_exact(&length, 4) || !length || length > MAX_TEMPLATE)
      return 4;
    void *data = malloc(length);
    if (!data || !read_exact(data, length) ||
        TemplateLoad(engine, &templ, data, length))
      return 5;
    free(data);
  } else if ((op != 'E' && op != 'P') || EnrolStart(engine))
    return 6;
  U ready = 0;
  if (!output(&ready, 4))
    return 7;
  while (read_exact(pixels, sizeof pixels)) {
    if (op == 'P') {
      if (PreprocessImage(engine, 0, 0, &image) || !output(pixels, IMAGE_BYTES))
        return 13;
      continue;
    }
    ZeroMemory(result, sizeof result);
    if (op == 'V' || op == 'G') {
      uint8_t original[IMAGE_BYTES];
      if (op == 'G') CopyMemory(original, pixels, IMAGE_BYTES);
      if (IdentifyImage(engine, result, &image, &templ, 1, info))
        return 8;
      U match = (result[0] == 1 && result[6] == 0);
      if (!output(&match, 4))
        return 8;
      if (op == 'G') {
        CopyMemory(pixels, original, IMAGE_BYTES);
        if (PreprocessImage(engine, 0, 0, &image) || !output(pixels, IMAGE_BYTES))
          return 13;
      }
      return 0;
    }
    if (EnrolAddImage(engine, result, &image))
      return 9;
    U progress = result[6];
    if (progress > 100 || !output(&progress, 4))
      return 10;
    if (progress == 100) {
      size_t size = 0;
      if (EnrolFinish(engine, &templ) ||
          TemplateGetSize(engine, templ, &size) || !size || size > MAX_TEMPLATE)
        return 11;
      void *data = malloc(size);
      if (!data || TemplateSave(engine, templ, data, size))
        return 12;
      length = (U)size;
      return !(output(&length, 4) && output(data, size));
    }
  }
  return 0;
}
