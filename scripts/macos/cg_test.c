// Exercise Cocoa's fallback image format offscreen with an X6 QMP frame.
#include <CoreGraphics/CoreGraphics.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv)
{
    unsigned w, h;
    FILE *src = argc == 2 ? fopen(argv[1], "rb") : NULL;
    if (!src || fscanf(src, "P6 %u %u 255", &w, &h) != 2 || fgetc(src) != '\n' ||
        !((w == 360 && h == 640) || (w == 640 && h == 360))) return 2;
    size_t stride = 4*w + 16;
    uint8_t *pixels = calloc(h, stride);
    uint8_t *out = calloc(h, stride);
    if (!pixels || !out) return 3;
    unsigned changes = 0;
    for (unsigned y = 0; y < h; y++) {
        for (unsigned x = 0; x < w; x++) {
            uint8_t rgb[3];
            if (fread(rgb, 1, 3, src) != 3) return 4;
            uint8_t *p = pixels + y*stride + 4*x;
            p[0] = rgb[2]; p[1] = rgb[1]; p[2] = rgb[0]; p[3] = 255;
            if (memcmp(p, pixels, 3)) changes++;
        }
    }
    if (!changes || fgetc(src) != EOF) return 5;
    fclose(src);
    CGColorSpaceRef cs = CGColorSpaceCreateDeviceRGB();
    CGDataProviderRef provider = CGDataProviderCreateWithData(NULL, pixels, stride*h, NULL);
    CGBitmapInfo fmt = kCGBitmapByteOrder32Little | kCGImageAlphaNoneSkipFirst;
    CGImageRef frame = CGImageCreate(w,h,8,32,stride,cs,fmt,provider,NULL,false,kCGRenderingIntentDefault);
    CGContextRef ctx = CGBitmapContextCreate(out,w,h,8,stride,cs,fmt);
    if (!frame || !ctx) return 6;
    CGContextSetInterpolationQuality(ctx,kCGInterpolationNone);
    CGContextSetShouldAntialias(ctx,false);
    CGContextDrawImage(ctx,CGRectMake(0,0,w,h),frame);
    CGContextFlush(ctx);
    for (unsigned y = 0; y < h; y++) {
        for (unsigned x = 0; x < w; x++) {
            size_t i = y*stride + x*4;
            if (memcmp(out+i,pixels+i,3)) return 7;
        }
    }
    CGContextRelease(ctx);
    CGImageRelease(frame);
    CGDataProviderRelease(provider);
    CGColorSpaceRelease(cs);
    free(out);
    free(pixels);
    printf("PASS CoreGraphics offscreen %u x %u, all RGB pixels match the guest\n", w, h);
    return 0;
}
