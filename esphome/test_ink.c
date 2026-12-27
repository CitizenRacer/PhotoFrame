// Host-only regression test. Feed the same synthetic photograph to the
// streaming decoder in different block sizes and compare every output byte.
#include <assert.h>
#include <stdio.h>
#include "components/photoframe/ink.h"

static Diffuser state;
static uint8_t expected[HEIGHT*WIDTH/2], actual[HEIGHT*WIDTH/2];

static void draw(unsigned side, uint8_t *out) {
  uint8_t tile[BAND*BAND*3];
  memset(&state,0,sizeof state);
  for(unsigned y=0;y<HEIGHT;y+=side){
    for(unsigned x=0;x<WIDTH;x+=side){
      for(unsigned j=0;j<side;j++) for(unsigned i=0;i<side;i++){
        uint8_t *pixel=tile+(j*side+i)*3;
        pixel[0]=(x+i)*255/(WIDTH-1);
        pixel[1]=(y+j)*255/(HEIGHT-1);
        pixel[2]=(x+i+y+j)%256;
      }
      assert(add_block(&state,tile,out,x,y,x+side-1,y+side-1));
    }
  }
  assert(state.y==HEIGHT && !state.x);
}

int main(void) {
  // A missing first block must fail before any input is read.
  assert(!add_block(&state,NULL,NULL,8,0,15,7));
  // Pure ink colors should incur zero error. Check the nibble order too.
  const uint8_t inks[][3]={{0,0,0},{255,255,255},{255,255,0},
                           {255,0,0},{0,0,255},{0,255,0}};
  for(unsigned i=0;i<WIDTH;i++) memcpy(state.rgb[0][i],inks[i%6],3);
  diffuse_row(&state,0,actual);
  assert(actual[0]==0x01 && actual[1]==0x23 && actual[2]==0x56);

  // Mid-gray must alternate from horizontal diffusion, then reverse on
  // the next row as the downward error crosses the band boundary.
  memset(&state,0,sizeof state);
  memset(state.rgb,128,sizeof state.rgb);
  diffuse_row(&state,0,actual);
  state.y++;
  diffuse_row(&state,0,actual);
  assert(actual[0]==0x10 && actual[WIDTH/2]==0x01);

  draw(8,expected);
  draw(16,actual);
  assert(!memcmp(expected,actual,sizeof actual));
  for(size_t i=0;i<sizeof actual;i++){
    assert(strchr("012356",'0'+(actual[i]>>4)));
    assert(strchr("012356",'0'+(actual[i]&15)));
  }
  printf("PASS full frame, palette and block boundaries (%zu bytes extra)\n",sizeof state);
}
