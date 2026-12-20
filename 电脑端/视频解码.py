"""接收手机独立编码的 Annex B 视频组，不跨问题保存解码状态。"""
from functools import lru_cache

VIDEO_METHODS=("H.264","H.265")
CODECS=("h264","hevc")


@lru_cache(maxsize=1)
def support():
    try:
        import av
    except (ImportError,OSError):
        return 0
    mask=0
    for i,codec in enumerate(CODECS):
        try:
            av.CodecContext.create(codec,"r")
        except (ValueError,RuntimeError):
            continue
        mask|=1<<i
    return mask


def decode_units(units,method,edge):
    if method not in (3,4) or not support() & (1<<(method-3)):
        raise ValueError("电脑端未安装对应的视频解码器")
    import av
    codec=av.CodecContext.create(CODECS[method-3],"r")
    codec.thread_count=1
    codec.options={"max_pixels":"1048576","err_detect":"explode"}
    output=[];kinds=[]

    def append(frames):
        for frame in frames:
            if (len(output)>=len(units) or (frame.width,frame.height)!=(edge*3//4,edge)
                or frame.is_corrupt or (not output and not frame.key_frame)
                or (frame.pts is not None and frame.pts!=len(output))):
                raise ValueError("视频帧尺寸、顺序或参考图无效")
            output.append(frame.to_image())
            kinds.append("整图" if frame.key_frame else "预测")
    try:
        for i,data in enumerate(units):
            if not data.startswith((b"\0\0\0\1",b"\0\0\1")):
                raise ValueError("缺少视频起始码")
            packet=av.Packet(data)
            packet.pts=packet.dts=i
            append(codec.decode(packet))
        append(codec.decode(None))
    except av.error.FFmpegError as error:
        raise ValueError("视频解码失败，请改用自适应压缩") from error
    if len(output)!=len(units):
        raise ValueError("视频未完整解码")
    return output,kinds
