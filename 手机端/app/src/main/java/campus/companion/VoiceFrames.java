package campus.companion;

import java.util.*;
import java.io.*;

/** 缩略图只用于选帧，真正发送的仍是原尺寸 JPEG。 */
final class VoiceFrames {
    static final int W=18,H=24;
    static final class Candidate {
        final long at; final int[] gray,rgb; final byte[] jpeg;
        final double sharp;
        Candidate(long stamp,int[] thumb,byte[] data) {
            this(stamp,thumb,null,data);
        }
        static Candidate fromRgb(long stamp,int[] pixels,byte[] data){
            int[] lum=new int[W*H];
            for(int i=0;i<lum.length;i++){
                int p=pixels[i];
                lum[i]=(77*((p>>16)&255)+150*((p>>8)&255)+29*(p&255))>>8;
            }
            return new Candidate(stamp,lum,pixels,data);
        }
        private Candidate(long stamp,int[] thumb,int[] colors,byte[] data){
            at=stamp;gray=thumb;rgb=colors;jpeg=data;
            int amount=0;
            for(int i=0;i<gray.length;i++){
                if(i%W>0)amount+=Math.abs(gray[i]-gray[i-1]);
                if(i>=W)amount+=Math.abs(gray[i]-gray[i-W]);
            }
            sharp=(double)amount/gray.length;
        }
        double difference(Candidate b){
            // 3×3 小块与全幅同时比较。色彩变化即使等亮也可发现，单像素噪声不会触发。
            int total=0,peak=0;
            for(int y=0;y<H;y+=3)for(int x=0;x<W;x+=3){
                int block=0;
                for(int dy=0;dy<3;dy++)for(int dx=0;dx<3;dx++){
                    int i=(y+dy)*W+x+dx;
                    int delta=Math.abs(gray[i]-b.gray[i]);
                    if(rgb!=null&&b.rgb!=null){
                        int a=rgb[i],c=b.rgb[i];
                        int color=Math.abs((a&255)-(c&255))+Math.abs(((a>>8)&255)-((c>>8)&255))
                                +Math.abs(((a>>16)&255)-((c>>16)&255));
                        delta=Math.max(delta,color/3);
                    }
                    block+=delta;
                }
                total+=block;peak=Math.max(peak,block);
            }
            return Math.max((double)total/gray.length,peak/27.0);
        }
    }
    private final ArrayList<Candidate> scenes=new ArrayList<>();
    private Candidate previous,tail;
    private boolean openingConfirmed;
    private void keep(Candidate frame){
        if(scenes.isEmpty()){scenes.add(frame);return;}
        Candidate last=scenes.get(scenes.size()-1);
        if(frame.at<=last.at)return;
        if(frame.difference(last)>=16){
            if(scenes.size()>=12){
                int discard=1;double min=Double.MAX_VALUE;
                for(int i=1;i<scenes.size()-1;i++){
                    double score=scenes.get(i).difference(scenes.get(0))+scenes.get(i).sharp*.12;
                    if(score<min){min=score;discard=i;}
                }
                scenes.remove(discard);
            }
            scenes.add(frame);
        }else if(frame.sharp>last.sharp*1.25&&frame.at-last.at<650000)
            scenes.set(scenes.size()-1,frame);
    }
    void add(Candidate c){
        if(previous!=null&&previous.at>=c.at)return;
        // 一个突然变化的中间帧可能正在移动。等邻近画面确认后再记作场景。
        if(previous==null)keep(c);
        else if(previous.difference(c)<13){
            Candidate stable=previous.sharp>=c.sharp?previous:c;
            if(!openingConfirmed){
                Candidate first=scenes.get(0);
                // 纯色画面也可能有用。只有首帧未获相邻帧印证、清晰度又明显低时才替换。
                if(first.difference(stable)>=16&&first.sharp<3&&stable.sharp>first.sharp*2+3)
                    scenes.set(0,stable);
                openingConfirmed=true;
            }
            keep(stable);
            tail=c;
        }
        previous=c;
    }
    List<Candidate> select(){
        if(scenes.isEmpty())return Collections.emptyList();
        Candidate first=scenes.get(0),last=scenes.get(scenes.size()-1);
        if(tail!=null&&tail.at>last.at&&tail.difference(last)<16&&tail.sharp>=last.sharp*.56)last=tail;
        if(previous.at>last.at&&previous.difference(last)>=16&&previous.sharp>=Math.max(3,last.sharp*.75))last=previous;
        Candidate middle=null;double best=0;
        for(Candidate c:scenes){
            if(c.at<=first.at||c.at>=last.at)continue;
            double score=Math.min(c.difference(first),c.difference(last));
            if(score>=15 && score>best){middle=c;best=score;}
        }
        List<Candidate> result=new ArrayList<>();
        if(middle==null&&last.difference(first)<16){
            result.add(first.sharp>last.sharp*1.2?first:last);
        }else{
            result.add(first);
            if(middle!=null)result.add(middle);
            if(last.at>first.at)result.add(last);
        }
        return result;
    }
    byte[] pack(int edge,long start,long origin,long release)throws IOException{
        List<Candidate> chosen=select();
        if(chosen.isEmpty()||origin<start||release<origin||release-start>17000000L)
            throw new IOException("没有可用的录音画面，请重新提问");
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        DataOutputStream out=new DataOutputStream(bytes);
        out.writeInt(0x4e565431);out.writeShort(edge);out.writeByte(chosen.size());out.writeByte(0);
        out.writeLong(start);out.writeLong(origin);out.writeLong(release);
        long prior=0;
        for(Candidate c:chosen){
            if(c.at<=prior||c.at>release||c.at<start-1200000L||(prior>0&&c.at<start)
                    ||c.jpeg.length<1||c.jpeg.length+bytes.size()+12>Link.MAX_IMAGE)
                throw new IOException("本次选帧时间或大小无效");
            out.writeLong(c.at);out.writeInt(c.jpeg.length);out.write(c.jpeg);prior=c.at;
        }
        return bytes.toByteArray();
    }
}
