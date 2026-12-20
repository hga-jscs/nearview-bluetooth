package campus.companion;

import java.io.*;
import java.util.*;

/** 只按单调时间挑选已有画面。采样不足时等待，不复制帧凑数。 */
final class FrameSeries {
    static final int[] COUNTS={2,3,4,5,10};
    static final int AVC=3,HEVC=4;
    static boolean validCount(int n){
        for(int v:COUNTS)if(n==v)return true;
        return false;
    }
    static final class Shot<T>{
        final T image;
        final long at;
        Shot(T image,long at){this.image=image;this.at=at;}
    }
    static final class Ring<T>{
        final ArrayDeque<Shot<T>> frames=new ArrayDeque<>();
        void add(T image,long at){
            if(!frames.isEmpty() && at<=frames.getLast().at)return;
            while(!frames.isEmpty()&&(frames.size()>=10||at-frames.getFirst().at>11000000L))frames.removeFirst();
            frames.add(new Shot<>(image,at));
        }
        List<Shot<T>> select(int count,int gap,long press){
            List<Shot<T>> selected=new ArrayList<>();
            if(frames.isEmpty()||!validCount(count))return selected;
            long newest=frames.getLast().at;
            if(press<newest||press-newest>1200000)return selected;
            for(int i=count-1;i>=0;i--){
                long target=newest-i*gap*1000L;
                Shot<T> best=null;
                for(Shot<T> s:frames){
                    if(!selected.isEmpty()&&s.at<=selected.get(selected.size()-1).at)continue;
                    if(best==null||Math.abs(s.at-target)<Math.abs(best.at-target))best=s;
                }
                if(best==null||Math.abs(best.at-target)>gap*450L){
                    selected.clear();return selected;
                }
                selected.add(best);
            }
            return selected;
        }
    }
    interface Pixels {int[] read(int index);}
    static byte[] encode(int edge,long[] times,long press,int gap,int method,int adjust,int trial,
                         Pixels source,FrameEncoder.Jpeg jpeg)throws IOException{
        FrameEncoder encoder=new FrameEncoder(edge);
        byte[][] blocks=new byte[times.length][];
        FrameEncoder.Reference base=null;
        for(int i=0;i<times.length;i++){
            FrameEncoder.Packet part=encoder.frame(source.read(i),method,i+1,base,jpeg);
            base=part.reference;blocks[i]=part.bytes;
        }
        return pack(edge,times,press,gap,method,adjust,trial,blocks);
    }
    static byte[] pack(int edge,long[] times,long press,int gap,int method,int adjust,int trial,
                       byte[][] blocks)throws IOException{
        if(!validCount(times.length)||blocks.length!=times.length)throw new IOException("画面组帧数不符");
        int size=20+times.length*12;
        for(byte[] data:blocks){
            if(data==null||data.length==0||data.length>Link.MAX_IMAGE-size)
                throw new IOException("画面组为空或超过 6 MiB，请降低分辨率或帧数。");
            size+=data.length;
        }
        ByteArrayOutputStream content=new ByteArrayOutputStream(size);
        DataOutputStream out=new DataOutputStream(content);
        out.writeInt(0x4e565331);out.writeShort(edge);out.writeByte(times.length);
        out.writeByte(method);out.writeByte(adjust);out.writeByte(trial);
        out.writeShort(gap);out.writeLong(press);
        for(int i=0;i<times.length;i++){
            out.writeLong(times[i]);out.writeInt(blocks[i].length);out.write(blocks[i]);
        }
        return content.toByteArray();
    }
}
