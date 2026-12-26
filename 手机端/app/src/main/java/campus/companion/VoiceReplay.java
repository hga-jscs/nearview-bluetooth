package campus.companion;

import java.io.*;
import java.util.*;
import java.util.concurrent.TimeUnit;

/** 由真实时钟驱动同一个录音队列和选帧器。图片与缩略图在按下前准备好。 */
final class VoiceReplay {
    static final int[] OFFSETS={5,15,40,50,80,90};
    final List<Long> targets=new ArrayList<>(),actual=new ArrayList<>();
    final List<Integer> selected=new ArrayList<>();
    final byte[] pcm;
    final byte[][] pictures;
    final int[][] colors;
    long origin,release;
    VoiceReplay(byte[] audio,byte[][] jpeg,int[][] rgb){
        if(audio.length==0||audio.length%640!=0||jpeg.length!=rgb.length||
            (jpeg.length!=0&&jpeg.length!=6))throw new IllegalArgumentException("回放素材不完整");
        pcm=audio;pictures=jpeg;colors=rgb;
    }
    void play(Mixed.Feed f){
        try{
            VoiceFrames frames=new VoiceFrames();
            f.origin=origin=Mixed.now();
            long duration=pcm.length/640*20000L;
            int i=0,j=0;
            while(i<pcm.length&&!f.cancelled){
                long audio=(i/640+1)*20000L;
                long image=j<pictures.length?duration*OFFSETS[j]/100:Long.MAX_VALUE;
                long goal=origin+Math.min(audio,image);
                long delay=goal-Mixed.now();
                if(delay>0)TimeUnit.MICROSECONDS.sleep(delay);
                if(f.cancelled)return;
                long at=Mixed.now();
                if(image<=audio){
                    targets.add(goal);actual.add(at);
                    frames.add(VoiceFrames.Candidate.fromRgb(at,colors[j],pictures[j]));
                    j++;
                }else{
                    f.pcm(Arrays.copyOfRange(pcm,i,i+640),at);
                    i+=640;
                }
            }
            if(f.cancelled)return;
            f.end();release=f.release;
            if(f.picture){
                for(VoiceFrames.Candidate c:frames.select())selected.add(actual.indexOf(c.at)+1);
                f.image(frames.pack(640,f.start,origin,release));
            }
        }catch(Exception ex){f.fail("定时回放失败");}
    }
    void run(Link link,Mixed.Feed f)throws Exception{
        f.live=f.dialogue=true;f.picture=pictures.length>0;
        f.width=480;f.height=640;f.read=false;f.entry="chat";
        Thread producer=new Thread(()->play(f),"VoiceReplay");
        producer.start();
        try{
            new Mixed(link,f,null).run("voice","D","live",0,0,0,4096);
        }finally{
            if(!f.finished)f.cancel();
            producer.join(1500);
        }
        if(producer.isAlive()||!f.error.isEmpty())throw new IOException("回放线程没有正常结束");
    }
}
