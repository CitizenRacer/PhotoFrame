#pragma once
#include <stdint.h>

// An ordered screen works on independent JPEG blocks without a full RGB bitmap.
// Index 4 is reserved by the two controllers. Pack the left pixel first.
static inline uint8_t ink(int x, int y, const uint8_t *rgb) {
  static const int screen[16]={0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5};
  static const uint8_t colors[][4]={{0,0,0,0},{255,255,255,1},{255,255,0,2},
                                   {255,0,0,3},{0,0,255,5},{0,255,0,6}};
  int bias=screen[(y%4)*4+x%4]*12-90, best=1000000;
  uint8_t code=0;
  for(int i=0;i<6;i++){
    int distance=0;
    for(int j=0;j<3;j++){
      int delta=rgb[j]+bias-colors[i][j];
      distance+=delta*delta;
    }
    if(distance<best){ best=distance; code=colors[i][3]; }
  }
  return code;
}
