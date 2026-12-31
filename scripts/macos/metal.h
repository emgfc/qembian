/* Optional native framebuffer presentation. The guest still supplies BGRA pixels.
 * Use shared memory for upload and a command-buffer-retained texture per frame.
 */
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

/* Both paths return a retained device. Some Macs expose only a
 * non-default device, and headless processes may expose none. */
static id<MTLDevice> sg_new_device(void)
{
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (!device) {
        NSArray<id<MTLDevice>> *devices = MTLCopyAllDevices();
        device = [[devices firstObject] retain];
        [devices release];
    }
    return device;
}

static id<MTLCommandBuffer> sg_copy_frame(id<MTLCommandQueue> queue,
                                         id<MTLTexture> target, const void *pixels,
                                         NSUInteger stride)
{
    NSUInteger w = target.width, h = target.height;
    if (!pixels || !w || !h || stride < 4*w || target.pixelFormat != MTLPixelFormatBGRA8Unorm) {
        return nil;
    }
    MTLTextureDescriptor *desc = [MTLTextureDescriptor
        texture2DDescriptorWithPixelFormat:target.pixelFormat width:w height:h mipmapped:NO];
    desc.storageMode = MTLStorageModeShared;
    id<MTLTexture> upload = [queue.device newTextureWithDescriptor:desc];
    if (!upload) {
        return nil;
    }
    [upload replaceRegion:MTLRegionMake2D(0,0,w,h) mipmapLevel:0
                withBytes:pixels bytesPerRow:stride];
    id<MTLCommandBuffer> cmd = [queue commandBuffer];
    id<MTLBlitCommandEncoder> blit = [cmd blitCommandEncoder];
    [blit copyFromTexture:upload sourceSlice:0 sourceLevel:0
             sourceOrigin:MTLOriginMake(0,0,0) sourceSize:MTLSizeMake(w,h,1)
                toTexture:target destinationSlice:0 destinationLevel:0
        destinationOrigin:MTLOriginMake(0,0,0)];
    [blit endEncoding];
    [upload release];
    return blit ? cmd : nil;
}

#ifndef SG_METAL_TEST
@interface SGMetalDisplay : NSObject {
    CAMetalLayer *surface;
    id<MTLCommandQueue> queue;
}
- (instancetype)initWithParent:(CALayer *)parent;
- (BOOL)show:(pixman_image_t *)image;
@end

@implementation SGMetalDisplay
- (instancetype)initWithParent:(CALayer *)parent
{
    self = [super init];
    if (!self) {
        return nil;
    }
    id<MTLDevice> device = sg_new_device();
    queue = [device newCommandQueue];
    [device release];
    if (!queue || !parent) {
        [self release];
        return nil;
    }
    surface = [[CAMetalLayer alloc] init];
    surface.device = queue.device;
    surface.pixelFormat = MTLPixelFormatBGRA8Unorm;
    surface.framebufferOnly = NO;
    surface.opaque = YES;
    surface.frame = parent.bounds;
    surface.autoresizingMask = kCALayerWidthSizable | kCALayerHeightSizable;
    surface.magnificationFilter = kCAFilterNearest;
    surface.allowsNextDrawableTimeout = YES;
    [parent addSublayer:surface];
    fprintf(stderr,"Syborg Metal display: %s\n", queue.device.name.UTF8String);
    return self;
}
- (BOOL)show:(pixman_image_t *)image
{
    if (!image || (pixman_image_get_format(image) != PIXMAN_x8r8g8b8 &&
                   pixman_image_get_format(image) != PIXMAN_a8r8g8b8)) {
        surface.hidden = YES;
        return NO;
    }
    CGSize size = CGSizeMake(pixman_image_get_width(image),pixman_image_get_height(image));
    if (!CGSizeEqualToSize(surface.drawableSize,size)) {
        surface.drawableSize = size;
    }
    id<CAMetalDrawable> drawable = [surface nextDrawable];
    /* A drawable still in flight may describe the previous orientation. */
    if (!drawable || drawable.texture.width != size.width ||
        drawable.texture.height != size.height || pixman_image_get_stride(image) <= 0) {
        surface.hidden = YES;
        return NO;
    }
    id<MTLCommandBuffer> cmd = sg_copy_frame(queue,drawable.texture,
        pixman_image_get_data(image),pixman_image_get_stride(image));
    surface.hidden = (cmd == nil);
    if (!cmd) {
        return NO;
    }
    [cmd presentDrawable:drawable];
    [cmd commit];
    return YES;
}
- (void)dealloc
{
    [surface removeFromSuperlayer];
    [surface release];
    [queue release];
    [super dealloc];
}
@end
#endif
