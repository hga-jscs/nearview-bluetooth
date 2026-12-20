package campus.companion;

import java.io.*;
import java.util.*;

/** 只按单调时间挑选已有画面。采样不足时等待，不复制帧凑数。 */
final class FrameSeries {
    static final class Shot<T>{
        final T image;
        final long at;
        Shot(T image,long at){this.image=image;this.at=at;}
    }
    static final class Ring<T>{
        final ArrayDeque<Shot<T>> frames=new ArrayDeque<>();
        void add(T image,long at){
            if(!frames.isEmpty() && at<=frames.getLast().at)return;
            while(!frames.isEmpty()&&(frames.size()>=10||at-frames.getFirst().at>4500000))frames.removeFirst();
            frames.add(new Shot<>(image,at));
        }
        List<Shot<T>> select(int count,int gap,long press){
            List<Shot<T>> selected=new ArrayList<>();
            if(frames.isEmpty()||count<2||count>4)return selected;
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
        FrameEncoder.Reference base=null;
        ByteArrayOutputStream content=new ByteArrayOutputStream();
        DataOutputStream out=new DataOutputStream(content);
        out.writeInt(0x4e565331);out.writeShort(edge);out.writeByte(times.length);
        out.writeByte(method);out.writeByte(adjust);out.writeByte(trial);
        out.writeShort(gap);out.writeLong(press);
        for(int i=0;i<times.length;i++){
            FrameEncoder.Packet part=encoder.frame(source.read(i),method,i+1,base,jpeg);
            base=part.reference;
            out.writeLong(times[i]);out.writeInt(part.bytes.length);out.write(part.bytes);
            if(content.size()>2097152)throw new IOException("画面组超过 2 MiB，请降低分辨率或帧数。");
        }
        return content.toByteArray();
    }
}
