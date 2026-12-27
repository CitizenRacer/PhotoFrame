// The S3 ROM decodes baseline JPEG directly into small RGB rectangles.
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include "esp32s3/rom/tjpgd.h"
#include "ink.h"

typedef struct { const uint8_t *data; size_t left; uint8_t *pixels; } stream;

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
  uint8_t *src=bitmap;
  if(area->right>=1200 || area->bottom>=1600) return 0;
  for(int y=area->top;y<=area->bottom;y++){
    for(int x=area->left;x<=area->right;x++,src+=3){
      uint8_t *byte=s->pixels+y*600+x/2;
      uint8_t value=ink(x,y,src);
      if(x%2) *byte=(*byte&0xf0)|value;
      else *byte=value<<4;
    }
  }
  return 1;
}

bool decode_photo(const uint8_t *data, size_t length, uint8_t *pixels) {
  stream input={data,length,pixels};
  JDEC decoder={0};
  void *work=malloc(8192);
  // Google crops to panel dimensions. Never display a partial or undersized image.
  bool ok=work && jd_prepare(&decoder,supply,work,8192,&input)==JDR_OK &&
          decoder.width==1200 && decoder.height==1600 &&
          jd_decomp(&decoder,block,0)==JDR_OK;
  free(work);
  return ok;
}
