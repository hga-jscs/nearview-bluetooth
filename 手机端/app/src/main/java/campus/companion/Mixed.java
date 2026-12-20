package campus.companion;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.TimeUnit;

/** 同一个调度器驱动手机与桌面协议测试。只有本线程写套接字，读线程推进累计确认。 */
final class Mixed {
    static final int AUDIO=12, AUDIO_END=13, IMG_BEGIN=14, ACK=15, CANCEL=16, TRACE=17;
    static final int MAX_FRAMES=1000;
    static long now(){return System.nanoTime()/1000L;}
    static final class Sample {
        final long at; final byte[] bytes;
        Sample(long at,byte[] bytes){this.at=at;this.bytes=bytes;}
    }
    static final class Feed {
        final long start=now();
        final ArrayDeque<Sample> audio=new ArrayDeque<>();
        volatile long release=-1, frameAt, imageAt;
        volatile byte[] jpeg;
        volatile boolean finished, cancelled;
        volatile String error="";
        volatile int total;
        volatile int width,height;
        volatile boolean live;
        synchronized void image(byte[] data){
            if(data==null||data.length<1||data.length>Link.MAX_IMAGE){fail("图像大小异常");return;}
            imageAt=now();jpeg=data;notifyAll();
        }
        synchronized void pcm(byte[] data,long at){
            if(cancelled||finished)return;
            if(data.length!=640||total>=MAX_FRAMES){fail("录音过长或音频帧异常");return;}
            audio.add(new Sample(at,data));total++;notifyAll();
        }
        synchronized void release(){if(release<0)release=now();notifyAll();}
        synchronized void end(){release();finished=true;notifyAll();}
        synchronized void cancel(){cancelled=true;release();notifyAll();}
        synchronized void fail(String why){error=why;cancel();}
    }
    interface Listen {void text(String value);void progress(int done,int total);}
    static final class Times {
        long ready=-1,first=-1,end=-1,accepted;
        int bytes,frames,early,peak,id; String response="",failure="";
    }
    static final class Asset {
        final String policy,photo,speech;
        final int rep,size,seconds,window;
        Asset(String line){
            String[] p=line.trim().split(" ");
            policy=p[0];photo=p[1];speech=p[2];rep=Integer.parseInt(p[3]);
            size=Integer.parseInt(p[4]);seconds=Integer.parseInt(p[5]);
            window=p.length>6?Integer.parseInt(p[6]):4096;
        }
    }
    static List<Asset> windowPlan(){
        ArrayList<Asset> rows=new ArrayList<>();
        for(int rep=1;rep<=5;rep++)for(int k=0;k<4;k++){
            int window=2048<<((k+rep-1)%4);
            rows.add(new Asset("D size120 voice1 "+rep+" 120 1 "+window));
        }
        return rows;
    }
    static byte[] load(InputStream in)throws IOException{
        try(InputStream source=in; ByteArrayOutputStream b=new ByteArrayOutputStream()){
            byte[] data=new byte[4096];int n;
            while((n=source.read(data))!=-1)b.write(data,0,n);
            return b.toByteArray();
        }
    }
    static List<Asset> plan(InputStream input)throws IOException{
        List<Asset> rows=new ArrayList<>();
        for(String s:new String(load(input),StandardCharsets.US_ASCII).split("\n"))
            if(!s.trim().isEmpty())rows.add(new Asset(s));
        return rows;
    }
    static Thread play(final Feed f,byte[] jpeg,final byte[] pcm){
        f.image(jpeg);
        Thread producer=new Thread(()->{
            try{
                if(pcm.length%640!=0)throw new IOException("录音长度不正确");
                for(int i=0;i<pcm.length&&!f.cancelled;i+=640){
                    long target=f.start+((long)i/640+1)*20000L;
                    long gap=target-now();if(gap>0)TimeUnit.MICROSECONDS.sleep(gap);
                    f.pcm(Arrays.copyOfRange(pcm,i,i+640),now());
                }
                f.end();
            }catch(Exception e){f.fail("回放中断");}
        },"PcmReplay");
        producer.setDaemon(true);producer.start();return producer;
    }
    private final Link link;
    private final Feed feed;
    private final int id;
    private final Times t=new Times();
    private final Listen listener;
    private volatile int ack;
    private volatile IOException broken;
    private volatile boolean stopped;
    private final List<long[]> trace=new ArrayList<>();
    Mixed(Link link,Feed feed,Listen listener){
        this.link=link;this.feed=feed;this.listener=listener;
        id=link.nextId();t.id=id;
    }
    private void signal(){synchronized(feed){feed.notifyAll();}}
    private void receive(){
        DataInputStream in=link.in;
        int sequence=0;
        try{
            while(true){
                if(in.readUnsignedShort()!=0x5651||in.readUnsignedByte()!=1)throw new IOException("协议错误");
                int kind=in.readUnsignedByte(),req=in.readInt(),seq=in.readInt(),n=in.readInt();
                if(req!=id||n<0||n>4096)throw new IOException("过期回复或帧长度异常");
                byte[] body=new byte[n];in.readFully(body);
                long at=now();
                if(kind==ACK){
                    if(n!=0||seq<=ack||feed.jpeg==null||seq>feed.jpeg.length)throw new IOException("累计确认无效");
                    ack=seq;signal();
                }else if(kind==Link.READY){
                    if(n!=0||t.ready!=-1||feed.release<0)throw new IOException("重复或过早确认");
                    t.ready=at-feed.release;
                }else if(kind==Link.TEXT){
                    if(seq!=sequence++||t.ready<0)throw new IOException("回答顺序异常");
                    if(t.first<0)t.first=at-feed.release;
                    t.response+=new String(body,StandardCharsets.UTF_8);
                    if(listener!=null&&!feed.cancelled)listener.text(t.response);
                }else if(kind==Link.ERROR){
                    t.failure=new String(body,StandardCharsets.UTF_8);
                    if(t.ready<0)throw new IOException(t.failure);
                }else if(kind==Link.DONE){
                    if(seq!=sequence)throw new IOException("回答不完整");
                    t.end=at-feed.release;return;
                }else throw new IOException("未知下行消息");
            }
        }catch(IOException e){broken=e;}
        finally{stopped=true;signal();}
    }
    private void check()throws IOException{if(broken!=null)throw broken;}
    private static byte[] utf8(String s){return s.getBytes(StandardCharsets.UTF_8);}
    private void traceBack()throws IOException{
        for(int from=0;from<trace.size();from+=96){
            ByteArrayOutputStream b=new ByteArrayOutputStream();
            DataOutputStream out=new DataOutputStream(b);
            for(int j=from;j<Math.min(trace.size(),from+96);j++){
                long[] x=trace.get(j);
                out.writeInt((int)x[0]);out.writeInt((int)x[1]);out.writeInt((int)x[2]);
                out.writeLong(x[3]-feed.start);out.writeLong(x[4]-feed.start);out.writeLong(x[5]-feed.start);
            }
            link.send(TRACE,id,from,b.toByteArray());
        }
    }
    Times run(String mode,String policy,String sample,int repeat,int size,int seconds,int window)throws IOException,InterruptedException{
        if(!Arrays.asList("A","B","C","D").contains(policy))throw new IOException("无效策略");
        String meta="{\"kind\":\"mixed\",\"mode\":\""+mode+"\",\"policy\":\""+policy+
          "\",\"sample\":\""+sample+"\",\"rep\":"+repeat+",\"size\":"+size+",\"seconds\":"+seconds+
          ",\"window\":"+window+",\"format\":\"pcm16le-16000-mono\",\"start\":"+feed.start+link.routeFields()+"}";
        link.send(Link.BEGIN,id,0,utf8(meta));
        Thread reader=new Thread(this::receive,"BluetoothAck");
        reader.setDaemon(true);reader.start();
        boolean audioEnded=false, imageEnded=false, announced=false;
        int imageSeq=0;
        long deadline=now()+175000000L;
        while(!audioEnded||!imageEnded){
            check();
            if(feed.cancelled)break;
            Sample audio=null;int action=0;
            synchronized(feed){
                if(feed.cancelled)break;
                Sample next=feed.audio.peek();
                boolean haveImage=feed.jpeg!=null&&!imageEnded;
                boolean eligible=haveImage&&(!policy.equals("A")||audioEnded);
                boolean room=!policy.equals("D")||!announced||t.bytes-ack+Math.min(1024,feed.jpeg.length-t.bytes)<=window;
                boolean fifo=policy.equals("B")&&eligible&&
                    ((next!=null&&feed.imageAt<=next.at)||(next==null&&feed.finished&&feed.imageAt<=feed.release));
                if(next!=null&&!fifo){audio=feed.audio.remove();action=AUDIO;}
                else if(!audioEnded&&feed.finished&&next==null&&!fifo)action=AUDIO_END;
                else if(eligible&&room)action=IMG_BEGIN;
                else{
                    if(now()>deadline)throw new IOException("等待流数据超时");
                    feed.wait(500);continue;
                }
            }
            if(action==AUDIO){
                long st=now();link.send(AUDIO,id,t.frames,audio.bytes);
                trace.add(new long[]{AUDIO,t.frames++,audio.bytes.length,audio.at,st,now()});
            }else if(action==AUDIO_END){
                link.send(AUDIO_END,id,t.frames,Link.EMPTY);audioEnded=true;
            }else{
                byte[] image=feed.jpeg;
                if(!announced){
                    link.send(IMG_BEGIN,id,0,utf8("{\"length\":"+image.length+",\"sha256\":\""+Link.digest(image)+"\"}"));
                    announced=true;
                }
                int count=Math.min(1024,image.length-t.bytes);
                byte[] part=Arrays.copyOfRange(image,t.bytes,t.bytes+count);
                long st=now();
                t.peak=Math.max(t.peak,t.bytes+count-ack);
                link.send(Link.DATA,id,imageSeq,part);
                long sent=now();
                trace.add(new long[]{Link.DATA,imageSeq++,count,feed.imageAt,st,sent});
                t.bytes+=count;
                if(feed.release<0||sent<=feed.release)t.early=t.bytes;
                if(t.bytes==image.length){link.send(Link.END,id,imageSeq,Link.EMPTY);imageEnded=true;}
            }
        }
        boolean aborted=false;
        while(!stopped){
            if(feed.cancelled&&!aborted){link.send(CANCEL,id,0,Link.EMPTY);aborted=true;}
            if(now()>deadline)throw new IOException("电脑响应超时");
            reader.join(60);
        }
        check();
        if(!feed.cancelled&&(t.ready<0||ack!=t.bytes))throw new IOException("没有收齐确认");
        if(feed.cancelled)t.failure=feed.error.isEmpty()?"已取消":feed.error;
        traceBack();
        String result="{\"release\":"+(feed.release-feed.start)+",\"ready\":"+t.ready+",\"first\":"+t.first+
            ",\"done\":"+t.end+",\"early\":"+t.early+",\"peak\":"+t.peak+
            ",\"imageReady\":"+(feed.imageAt-feed.start)+",\"frameAge\":"+(feed.frameAt==0?0:feed.start-feed.frameAt)+
            ",\"width\":"+feed.width+",\"height\":"+feed.height+",\"cancel\":"+feed.cancelled+"}";
        link.send(Link.RESULT,id,0,utf8(result));
        link.read(Link.DONE,id,0);
        return t;
    }
}
