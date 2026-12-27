#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <string.h>

enum { WIDTH=1200, HEIGHT=1600, BAND=16 };

// The S3 JPEG decoder emits 8- or 16-row blocks in raster order. Assemble
// one horizontal band so diffusion crosses both horizontal and vertical seams.
typedef struct {
  uint8_t rgb[BAND][WIDTH][3];
  // Errors are weighted in sixteenths. Padding absorbs off-panel neighbors.
  int16_t errors[2][WIDTH+2][3];
  unsigned x, y, rows;
} Diffuser;

static inline void diffuse_row(Diffuser *d, unsigned row, uint8_t *out) {
  // The panel reserves index 4. Each palette entry ends with its wire code.
  static const uint8_t inks[][4]={{0,0,0,0},{255,255,255,1},{255,255,0,2},
                                  {255,0,0,3},{0,0,255,5},{0,255,0,6}};
  unsigned y=d->y+row;
  int16_t (*now)[3]=d->errors[y%2], (*next)[3]=d->errors[1-y%2];
  memset(next,0,sizeof d->errors[0]);
  for(unsigned x=0;x<WIDTH;x++){
    int rgb[3];
    for(int c=0;c<3;c++){
      int sum=now[x+1][c];
      int value=d->rgb[row][x][c]+(sum+(sum<0?-8:8))/16;
      rgb[c]=value<0?0:value>255?255:value;
    }
    int best=3*255*255+1;
    unsigned chosen=0;
    for(unsigned i=0;i<6;i++){
      int distance=0;
      for(int c=0;c<3;c++){
        int delta=rgb[c]-inks[i][c];
        distance+=delta*delta;
      }
      if(distance<best){best=distance; chosen=i;}
    }
    uint8_t *byte=out+(y*WIDTH+x)/2;
    if(x%2) *byte|=inks[chosen][3];
    else *byte=inks[chosen][3]<<4;

    // Floyd–Steinberg distributes the residual to right, lower left,
    // below and lower right. Round only after all contributions arrive.
    for(int c=0;c<3;c++){
      int error=rgb[c]-inks[chosen][c];
      now[x+2][c]+=7*error;
      next[x][c]+=3*error;
      next[x+1][c]+=5*error;
      next[x+2][c]+=error;
    }
  }
}

static inline bool add_block(Diffuser *d, const uint8_t *src, uint8_t *out,
                             unsigned left, unsigned top, unsigned right, unsigned bottom) {
  // Reject gaps and reordered blocks before reading uninitialized pixels.
  if(left!=d->x || top!=d->y || right<left || right>=WIDTH ||
     bottom<top || bottom>=HEIGHT || bottom-top>=BAND) return false;
  unsigned rows=bottom-top+1, bytes=(right-left+1)*3;
  if(left && rows!=d->rows) return false;
  d->rows=rows;
  for(unsigned r=0;r<rows;r++) memcpy(&d->rgb[r][left],src+r*bytes,bytes);
  d->x=right+1;
  if(d->x==WIDTH){
    for(unsigned r=0;r<rows;r++) diffuse_row(d,r,out);
    d->y+=rows;
    d->x=0;
  }
  return true;
}
