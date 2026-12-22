package campus.companion;

import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import java.util.ArrayDeque;

/** 本轮独占播放队列。后台写入，第一句可先播放，始终允许前台中止。 */
final class SegmentPlayer extends Thread {
    private static final class Clip {
        final boolean progress;final byte[] pcm;
        Clip(boolean p,byte[] data){progress=p;pcm=data;}
    }
    private final ArrayDeque<Clip> queue=new ArrayDeque<>();
    private boolean closed,finalOnly,ended;
    private int bytes,revision;
    private final Runnable failure;
    private AudioTrack track;
    SegmentPlayer(Runnable failure){super("SentencePlayer");this.failure=failure;setDaemon(true);}
    synchronized void offer(boolean progress,byte[] pcm){
        if(closed||ended||(progress&&finalOnly))return;
        if(bytes+pcm.length>4800000){shutdown();failure.run();return;}
        queue.add(new Clip(progress,pcm));bytes+=pcm.length;notifyAll();
    }
    synchronized void prioritize(){finalOnly=true;clearProgress();}
    synchronized void clearProgress(){
        revision++;
        while(!queue.isEmpty()&&queue.peek().progress)bytes-=queue.remove().pcm.length;
    }
    synchronized void end(){ended=true;notifyAll();}
    synchronized void shutdown(){
        closed=true;queue.clear();bytes=0;
        if(track!=null)try{track.pause();track.flush();}catch(IllegalStateException ignored){}
        notifyAll();interrupt();
    }
    @Override public void run(){
        AudioTrack out=null;
        try{
            int channel=AudioFormat.CHANNEL_OUT_MONO,encoding=AudioFormat.ENCODING_PCM_16BIT;
            int buffer=Math.max(6400,AudioTrack.getMinBufferSize(16000,channel,encoding));
            long samples=0;
            while(true){
                Clip clip;int active;
                synchronized(this){
                    while(queue.isEmpty()&&!closed&&!ended)wait();
                    if(closed)return;
                    if(queue.isEmpty())break;
                    active=revision;clip=queue.remove();bytes-=clip.pcm.length;
                    if(out==null){
                        out=new AudioTrack(AudioManager.STREAM_MUSIC,16000,channel,encoding,buffer,AudioTrack.MODE_STREAM);
                        track=out;out.play();
                    }
                }
                for(int i=0;i<clip.pcm.length;){
                    synchronized(this){if(closed)return;if(clip.progress&&(finalOnly||active!=revision))break;}
                    int n=out.write(clip.pcm,i,Math.min(2048,clip.pcm.length-i));
                    if(n<=0)throw new IllegalStateException("播放失败");
                    samples+=n/2;i+=n;
                }
            }
            if(out!=null){
                long deadline=Mixed.now()+3000000;
                while((out.getPlaybackHeadPosition()&0xffffffffL)<samples&&Mixed.now()<deadline)sleep(18);
            }
        }catch(InterruptedException ex){interrupt();}
        catch(RuntimeException ex){synchronized(this){if(!closed)failure.run();}}
        finally{
            synchronized(this){closed=true;track=null;queue.clear();}
            if(out!=null)out.release();
        }
    }
}
