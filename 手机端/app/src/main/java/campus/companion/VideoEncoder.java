package campus.companion;

import android.graphics.Bitmap;
import android.media.*;
import android.media.MediaCodecInfo.CodecCapabilities;
import java.io.*;
import java.nio.ByteBuffer;
import java.util.*;

/** 一次提问使用一个独立的视频序列。按显示顺序输出，每张采样图对应一个访问单元。 */
final class VideoEncoder {
    private static final int PLANAR=CodecCapabilities.COLOR_FormatYUV420Planar;
    private static final int SEMI=CodecCapabilities.COLOR_FormatYUV420SemiPlanar;
    private static final int FLEX=CodecCapabilities.COLOR_FormatYUV420Flexible;
    private static final int FPS=10;
    private static final class Option {
        final String name,mime;
        final int format;
        Option(String name,String mime,int format){this.name=name;this.mime=mime;this.format=format;}
    }
    private static List<Option> options(int method,int edge){
        List<Option> result=new ArrayList<>();
        String mime=method==FrameSeries.AVC?"video/avc":"video/hevc";
        try{
            for(MediaCodecInfo info:new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()){
                if(!info.isEncoder())continue;
                try{
                    CodecCapabilities caps=info.getCapabilitiesForType(mime);
                    if(!caps.getVideoCapabilities().isSizeSupported(edge*3/4,edge))continue;
                    for(int wanted:new int[]{SEMI,PLANAR,FLEX}){
                        for(int offered:caps.colorFormats)if(offered==wanted)
                            result.add(new Option(info.getName(),mime,wanted));
                    }
                }catch(RuntimeException ignored){}
            }
        }catch(RuntimeException ignored){}
        return result;
    }
    static int support(int edge){
        return (options(FrameSeries.AVC,edge).isEmpty()?0:1)|(options(FrameSeries.HEVC,edge).isEmpty()?0:2);
    }
    static byte[][] encode(List<FrameSeries.Shot<Bitmap>> shots,int method)throws IOException {
        int h=shots.get(0).image.getHeight();
        long deadline=System.nanoTime()+15000000000L;
        for(Option option:options(method,h)){
            if(System.nanoTime()>deadline||Thread.currentThread().isInterrupted())break;
            MediaCodec codec=null;
            try{
                codec=MediaCodec.createByCodecName(option.name);
                return process(codec,option,shots,h*3/4,h,deadline);
            }catch(IOException|RuntimeException ignored){
                // 部分旧机型只接受厂商公布格式中的一种，继续尝试其余格式。
            }finally{
                if(codec!=null)try{codec.release();}catch(RuntimeException ignored){}
            }
        }
        throw new IOException((method==FrameSeries.AVC?"H.264":"H.265")+" 无法编码当前画面，请换分辨率或改用自适应。");
    }
    private static byte[][] process(MediaCodec codec,Option option,List<FrameSeries.Shot<Bitmap>> shots,
                                    int w,int h,long deadline)throws IOException{
        MediaFormat format=MediaFormat.createVideoFormat(option.mime,w,h);
        format.setInteger(MediaFormat.KEY_COLOR_FORMAT,option.format);
        format.setInteger(MediaFormat.KEY_BIT_RATE,Math.max(300000,w*h*3));
        // 固定编码时基只用于码率控制。真实采样时刻独立写入 NVS1 帧头。
        format.setInteger(MediaFormat.KEY_FRAME_RATE,FPS);
        format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,2);
        codec.configure(format,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);codec.start();
        int[] pixels=new int[w*h];
        byte[] yuv=new byte[w*h*3/2];
        byte[][] units=new byte[shots.size()][];
        MediaCodec.BufferInfo info=new MediaCodec.BufferInfo();
        ByteArrayOutputStream headers=new ByteArrayOutputStream();
        int input=0,output=0,total=0;
        boolean sentEnd=false;
        long lastTime=Long.MIN_VALUE;
        while(System.nanoTime()<deadline&&!Thread.currentThread().isInterrupted()){
            if(!sentEnd){
                int slot=codec.dequeueInputBuffer(5000);
                if(slot>=0){
                    long pts=input*1000000L/FPS;
                    if(input==shots.size()){
                        codec.queueInputBuffer(slot,0,0,pts,MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                        sentEnd=true;
                    }else{
                        shots.get(input).image.getPixels(pixels,0,w,0,0,w,h);
                        VideoPixels.convert(pixels,w,h,yuv,option.format==SEMI);
                        if(option.format==FLEX){
                            Image image=codec.getInputImage(slot);
                            if(image==null)throw new IOException("没有可写视频平面");
                            Image.Plane[] planes=image.getPlanes();
                            copyPlane(planes[0],yuv,0,w,h);
                            copyPlane(planes[1],yuv,w*h,w/2,h/2);
                            copyPlane(planes[2],yuv,w*h*5/4,w/2,h/2);
                        }else{
                            ByteBuffer buf=codec.getInputBuffer(slot);buf.clear();buf.put(yuv);
                        }
                        codec.queueInputBuffer(slot,0,yuv.length,pts,0);input++;
                    }
                }
            }
            int slot=codec.dequeueOutputBuffer(info,sentEnd?10000:2000);
            if(slot==MediaCodec.INFO_OUTPUT_FORMAT_CHANGED){
                MediaFormat out=codec.getOutputFormat();
                if(headers.size()==0)for(int i=0;i<3;i++){
                    ByteBuffer csd=out.getByteBuffer("csd-"+i);
                    if(csd!=null)headers.write(VideoPixels.annexB(csd.duplicate()));
                }
            }
            if(slot<0)continue;
            try{
                if(info.size>0){
                    ByteBuffer buf=codec.getOutputBuffer(slot);
                    buf.limit(info.offset+info.size);buf.position(info.offset);
                    byte[] data=VideoPixels.annexB(buf);
                    if((info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)!=0){
                        if(headers.size()==0)headers.write(data);
                    }else{
                        if(output>=units.length||info.presentationTimeUs<=lastTime)
                            throw new IOException("编码帧重排");
                        lastTime=info.presentationTimeUs;
                        if(output==0&&headers.size()>0){headers.write(data);data=headers.toByteArray();}
                        total+=data.length;
                        if(total>Link.MAX_IMAGE)throw new IOException("视频过大");
                        units[output++]=data;
                    }
                }
            }finally{codec.releaseOutputBuffer(slot,false);}
            if((info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0){
                if(sentEnd&&output==units.length)return units;
                break;
            }
        }
        throw new IOException("未获取完整的视频序列");
    }
    private static void copyPlane(Image.Plane plane,byte[] source,int pos,int width,int height){
        ByteBuffer data=plane.getBuffer();
        int start=data.position(),step=plane.getPixelStride();
        for(int y=0;y<height;y++){
            int offset=start+y*plane.getRowStride();
            if(step==1){data.position(offset);data.put(source,pos,width);pos+=width;}
            else for(int x=0;x<width;x++)data.put(offset+x*step,source[pos++]);
        }
    }
}
