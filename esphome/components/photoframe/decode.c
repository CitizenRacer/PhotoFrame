// The S3 ROM decodes baseline JPEG directly into small RGB rectangles.
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include "esp32s3/rom/tjpgd.h"
#include "ink.h"
#include "esp_heap_caps.h"

typedef struct { const uint8_t *data; size_t left; uint8_t *pixels; Diffuser *d; } stream;

static UINT supply(JDEC *decoder, BYTE *buf, UINT count) {
  stream *s=decoder->device;
  if(count>s->left) count=s->left;
  if(buf) memcpy(buf,s->data,count);
  s->data+=count;
  s->left-=count;
  return count;
}

static UINT block(JDEC *decoder, void *bitmap, JRECT *area) {
  stream *s=decoder->device;
  return add_block(s->d,bitmap,s->pixels,area->left,area->top,area->right,area->bottom);
}

bool decode_photo(const uint8_t *data, size_t length, uint8_t *pixels) {
  // A fresh state per attempt prevents a failed decode contaminating the next.
  Diffuser *d=heap_caps_calloc(1,sizeof *d,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
  if(!d) return false;
  stream input={data,length,pixels,d};
  JDEC decoder={0};
  void *work=malloc(8192);
  // Google crops to panel dimensions. Never display a partial or undersized image.
  bool ok=work && jd_prepare(&decoder,supply,work,8192,&input)==JDR_OK &&
          decoder.width==WIDTH && decoder.height==HEIGHT &&
          jd_decomp(&decoder,block,0)==JDR_OK && d->y==HEIGHT;
  free(d);
  free(work);
  return ok;
}
