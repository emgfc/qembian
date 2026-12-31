#import <Foundation/Foundation.h>
#define SG_METAL_TEST
#include "metal.h"
int main(void) {
    @autoreleasepool {
        id<MTLDevice> d = sg_new_device();
        if (!d) {
            fprintf(stderr,"No Metal device visible in this process\n");
            return 77;
        }
        id<MTLCommandQueue> queue = [d newCommandQueue];
        for (unsigned landscape=0; landscape<2; ++landscape) {
        const NSUInteger w=landscape?640:360, h=landscape?360:640, stride=w*4+16;
        NSMutableData *pattern = [NSMutableData dataWithLength:stride*h];
        NSMutableData *out = [NSMutableData dataWithLength:w*4*h];
        uint8_t *src=pattern.mutableBytes;
        for (NSUInteger y=0;y<h;y++) {
            for (NSUInteger x=0;x<w;x++) {
                uint8_t *p=src+y*stride+x*4;
                p[0]=x; p[1]=y; p[2]=(x^y); p[3]=255;
            }
        }
        MTLTextureDescriptor *desc=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm width:w height:h mipmapped:NO];
        desc.storageMode=MTLStorageModeShared;
        id<MTLTexture> target=[d newTextureWithDescriptor:desc];
        if (sg_copy_frame(queue,target,src,1)) return 1;
        id<MTLCommandBuffer> cmd=sg_copy_frame(queue,target,src,stride);
        [cmd commit];
        [cmd waitUntilCompleted];
        if (cmd.status!=MTLCommandBufferStatusCompleted) return 2;
        [target getBytes:out.mutableBytes bytesPerRow:w*4 fromRegion:MTLRegionMake2D(0,0,w,h) mipmapLevel:0];
        for (NSUInteger y=0;y<h;y++)
            if (memcmp(src+y*stride,(const uint8_t *)out.bytes+y*w*4,w*4)) return 3;
        printf("PASS %s Metal %lu x %lu, padded-stride BGRA, exact GPU readback\n",d.name.UTF8String,(unsigned long)w,(unsigned long)h);
        [target release];
        }
        [queue release]; [d release];
    }
    return 0;
}
