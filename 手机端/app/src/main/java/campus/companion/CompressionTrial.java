package campus.companion;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;

/** 三种方法各发一段六帧序列，循环轮换起始方法，共三遍。不接相机、麦克风或推理服务。 */
final class CompressionTrial {
    static final int FRAMES=6, COUNT=54;
    static final String[] CASES={"首帧","静止","细节变化","分散变化","轻微平移","场景切换"};
    interface Progress {void show(int done,String text);}
    interface Stop {boolean requested();}
    static int method(int i){return (i/18+i/6)%3;}
    static int[] source(int repeat,int frame){
        int[] rgb=new int[480*640];
        for(int y=0;y<640;y++)for(int x=0;x<480;x++){
            int a=Math.max(0,x-(frame==4?2:0)),b=Math.min(639,y+(frame==4?1:0));
            int texture=(a*37+b*17+(a*b>>3)+repeat*29)&31;
            int v=38+texture+((a/40+b/40)%2)*27;
            int pixel=(v<<16)|((v+21)<<8)|(v+42);
            if(a>=80&&a<400&&b>=130&&b<510)pixel=0xedeff5;
            if(a>=144&&a<336&&b>=252&&b<388)pixel=0x3052d8;
            if(frame==2&&x>=210&&x<214&&y>=285&&y<291)pixel=0xffffff;
            if(frame==3&&((x>=34&&x<90&&y>=68&&y<116)||(x>=382&&x<436&&y>=546&&y<608)))pixel=0xffb320;
            if(frame==5)pixel=0xd4813f+texture*0x010101;
            rgb[y*480+x]=0xff000000|pixel;
        }
        return rgb;
    }
    static String hash(int[] rgb)throws IOException{
        ByteBuffer b=ByteBuffer.allocate(rgb.length*4);
        b.asIntBuffer().put(rgb);
        return Link.digest(b.array());
    }
    static int run(Link link,FrameEncoder.Jpeg jpeg,Progress progress,Stop stop)throws IOException{
        FrameEncoder.Reference reference=null;
        for(int i=0;i<COUNT;i++){
            if(stop.requested())return i;
            int method=method(i),frame=i%FRAMES,req=link.nextId();
            if(frame==0)reference=null;
            progress.show(i,FrameEncoder.METHODS[method]+"  ·  "+CASES[frame]);
            int[] pixels=source(i/18,frame);
            String raw=hash(pixels);
            long start=System.nanoTime();
            FrameEncoder.Packet packet=FrameEncoder.encode(pixels,method,i+1,reference,jpeg);
            long encoded=(System.nanoTime()-start)/1000;
            byte[] data=packet.bytes;
            String meta="{\"kind\":\"compression\",\"index\":"+i+",\"method\":"+method+
                ",\"source\":\""+raw+"\",\"encode\":"+encoded+",\"length\":"+data.length+
                ",\"sha256\":\""+Link.digest(data)+"\"}";
            byte[] header=meta.getBytes(StandardCharsets.UTF_8);
            long send=System.nanoTime();
            link.send(Link.BEGIN,req,0,header);
            int seq=0;
            for(int pos=0;pos<data.length;pos+=1024){
                int n=Math.min(1024,data.length-pos);
                link.send(Link.DATA,req,seq++,java.util.Arrays.copyOfRange(data,pos,pos+n));
            }
            link.send(Link.END,req,seq,Link.EMPTY);
            link.read(Link.READY,req,0);
            long end=System.nanoTime();
            byte[] result=ByteBuffer.allocate(16).putLong((end-send)/1000).putLong((end-start)/1000).array();
            link.send(Link.RESULT,req,0,result);link.read(Link.DONE,req,0);
            reference=packet.reference;
        }
        return COUNT;
    }
}
