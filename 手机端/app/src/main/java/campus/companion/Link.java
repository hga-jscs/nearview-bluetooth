package campus.companion;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.Locale;
import java.util.UUID;

/** 一个工作线程独占 RFCOMM 读写。标准 JDK 也能运行同一段传输代码。 */
final class Link {
    static final int MAX_IMAGE=6*1024*1024;
    static final UUID SERVICE=UUID.fromString("a5f16b86-23d2-4a1e-90ba-e1a68374bd26");
    static final int HELLO=1, PING=2, PONG=3, BEGIN=4, DATA=5, END=6, READY=7,
        TEXT=8, DONE=9, ERROR=10, RESULT=11, SPEAK=18, REPLY_AUDIO=19, AUDIO_LOADED=20,
        SYNC=21,SYNC_END=22,METER=23,PLAY_REPORT=24;
    static final int PROGRESS=25,SENTENCE=26,SOUND=27,SOUND_END=28,TEXT_END=29,VOICE_END=30,MUTE=31,VOICE_PROFILE=32,DROP_SOUND=33,PLAN=34,ALERT=35;
    static final int WARM_ROLE=36,ASK_FORM=37,FORM_ANSWER=38,DICTATE=39,DICTATE_END=40,FORM_DRAFT=41,FORM_CLOSED=42;
    static final byte[] EMPTY=new byte[0];
    static final int[] SIZES={10,40,80,160};
    final DataInputStream in;
    private final DataOutputStream out;
    private int lastId=0;
    // -1 表示兼容旧电脑。选择和同意状态属于本次请求，不能沿用上一题。
    int route=-1;
    String routeFields(){
        if(route<0)return "";
        return ",\"route\":"+route+(route==0?"":",\"confirm\":true");
    }
    int nextId(){return ++lastId;}
    String queue(String body)throws IOException{
        byte[] bytes=body.getBytes(StandardCharsets.UTF_8);
        if(bytes.length>4096)throw new IOException("队列记录过长");
        send(43,0,0,bytes);
        return read(43,0,0);
    }

    interface Reply { void show(String value); }
    static final class Times {
        long ping, ready, first=-1, done=-1;
        int id;
    }

    Link(InputStream input, OutputStream output) {
        in=new DataInputStream(new BufferedInputStream(input,8192));
        out=new DataOutputStream(new BufferedOutputStream(output,8192));
    }
    private void write(int type,int id,int seq,byte[] data,int offset,int length) throws IOException {
        out.writeShort(0x5651);
        out.writeByte(1);out.writeByte(type);
        out.writeInt(id);out.writeInt(seq);out.writeInt(length);
        out.write(data,offset,length);
    }
    void send(int type,int id,int seq,byte[] data) throws IOException {
        write(type,id,seq,data,0,data.length);out.flush();
    }
    String read(int expected,int id,int seq) throws IOException {
        byte[] bytes=packet(expected,id,seq);
        return bytes==null?null:new String(bytes,StandardCharsets.UTF_8);
    }
    private byte[] packet(int expected,int id,int seq) throws IOException {
        if(in.readUnsignedShort()!=0x5651||in.readUnsignedByte()!=1)throw new IOException("消息版本不一致");
        int kind=in.readUnsignedByte(),req=in.readInt(),number=in.readInt(),length=in.readInt();
        if(req!=id||length<0||length>16384)throw new IOException("收到无效的回答编号或长度");
        byte[] bytes=new byte[length];in.readFully(bytes);
        if(kind==ERROR) throw new IOException(new String(bytes,StandardCharsets.UTF_8));
        if(number!=seq)throw new IOException("回复序号错误");
        if((expected==TEXT||expected==REPLY_AUDIO)&&kind==DONE&&length==0)return null;
        if(kind!=expected || (kind==TEXT && length==0))throw new IOException("响应类型错误");
        return bytes;
    }
    // 只请求本轮回答，检测用编号 0。电脑不会接收任意待朗读文本。
    byte[] speech(boolean check) throws IOException {
        return receiveSpeech(check?0:lastId,EMPTY);
    }
    static String voicePrefs(String normal,String butler,int speed){
        StringBuilder value=new StringBuilder();
        if(!normal.isEmpty())value.append(",\"role\":\"").append(quote(normal)).append('"');
        if(!butler.isEmpty())value.append(",\"butler\":\"").append(quote(butler)).append('"');
        if(speed!=0)value.append(",\"speed\":").append(speed);
        return value.length()==0?"{}":"{"+value.substring(1)+"}";
    }
    byte[] roleCheck(boolean butler,String preferences)throws IOException{
        String check="{\"butler\":"+butler+",\"voicePrefs\":"+preferences+"}";
        return receiveSpeech(0,check.getBytes(StandardCharsets.UTF_8));
    }
    void warmRole(boolean butler,String preferences)throws IOException{
        String body="{\"butler\":"+butler+",\"voicePrefs\":"+preferences+"}";
        send(WARM_ROLE,0,0,body.getBytes(StandardCharsets.UTF_8));
        read(DONE,0,0);
    }
    byte[] photoSpeech(String preferences)throws IOException{
        return receiveSpeech(lastId,("{\"voicePrefs\":"+preferences+"}").getBytes(StandardCharsets.UTF_8));
    }
    private byte[] receiveSpeech(int id,byte[] request)throws IOException{
        send(SPEAK,id,0,request);
        String expected=read(READY,id,0);
        ByteArrayOutputStream data=new ByteArrayOutputStream();
        for(int i=0;;i++){
            byte[] part=packet(REPLY_AUDIO,id,i);
            if(part==null)break;
            if(part.length==0||part.length>4096||(part.length&1)!=0||data.size()+part.length>32000*30)
                throw new IOException("朗读音频长度错误");
            data.write(part);
        }
        byte[] pcm=data.toByteArray();
        return pcm.length>0&&digest(pcm).equals(expected)?pcm:EMPTY;
    }
    void confirmPlayback(long elapsed)throws IOException{
        send(AUDIO_LOADED,lastId,1,java.nio.ByteBuffer.allocate(8).putLong(elapsed).array());
    }
    void confirmSpeech(boolean check,boolean loaded) throws IOException {
        send(AUDIO_LOADED,check?0:lastId,loaded?1:0,EMPTY);
    }
    String hello(String meta) throws IOException {
        send(HELLO,0,0,meta.getBytes(StandardCharsets.UTF_8)); return read(READY,0,0);
    }
    private static long micros(long start){return (System.nanoTime()-start)/1000;}
    long syncedAt;
    double clockRadius;
    boolean aligned;
    void synchronize() throws IOException {
        ByteArrayOutputStream times=new ByteArrayOutputStream();
        DataOutputStream report=new DataOutputStream(times);
        for(int i=0;i<9;i++){
            java.nio.ByteBuffer start=java.nio.ByteBuffer.allocate(8);
            long t1=System.nanoTime()/1000;
            send(SYNC,0,i,start.putLong(t1).array());
            byte[] sample=packet(SYNC,0,i);
            long t4=System.nanoTime()/1000;
            if(sample.length!=24||java.nio.ByteBuffer.wrap(sample).getLong()!=t1)throw new IOException("对时响应不符");
            report.writeLong(t4);
        }
        send(SYNC_END,0,9,times.toByteArray());
        byte[] value=packet(SYNC_END,0,9);
        if(value.length!=17)throw new IOException("对时结果无效");
        java.nio.ByteBuffer result=java.nio.ByteBuffer.wrap(value);
        result.getLong();
        clockRadius=result.getLong()/1000.0;
        aligned=result.get()!=0;
        syncedAt=System.nanoTime();
    }
    void meter(byte[] report)throws IOException{
        if(report.length>4096)throw new IOException("电量记录过长");
        send(METER,0,0,report);read(DONE,0,0);
    }
    long ping() throws IOException {
        long t=System.nanoTime();
        send(PING,0,0,EMPTY);read(PONG,0,0);return micros(t);
    }
    static byte[] sample(int size,int repeat) {
        byte[] bytes=new byte[size*1024];
        for(int i=0;i<bytes.length;i++) bytes[i]=(byte)(i*37+(i>>>8)+repeat*17);
        return bytes;
    }
    static String digest(byte[] data) throws IOException {
        try {
            StringBuilder text=new StringBuilder();
            for(byte b:MessageDigest.getInstance("SHA-256").digest(data))
                text.append(String.format(Locale.US,"%02x",b&255));
            return text.toString();
        }catch(NoSuchAlgorithmException e){throw new IOException(e);}
    }
    static String quote(String value) {
        StringBuilder text=new StringBuilder();
        for(int i=0;i<value.length();i++){
            char c=value.charAt(i);
            if(c=='"'||c=='\\') text.append('\\');
            text.append(c<' '?' ':c);
        }
        return text.toString();
    }
    Times transfer(byte[] bytes,int repeat,String question,Reply reply) throws IOException {
        return transfer(bytes,repeat,question,reply,-1,0);
    }
    Times transfer(byte[] bytes,int repeat,String question,Reply reply,long encodingUs,long actionUs) throws IOException {
        if(bytes.length<1||bytes.length>MAX_IMAGE)throw new IOException("图片超过 6 MiB 或文件为空");
        int id=++lastId,seq=0;
        boolean photo=question!=null;
        String meta="{\"kind\":\""+(photo?"image":"bulk")+"\",\"length\":"+bytes.length+
                ",\"repeat\":"+repeat+",\"sha256\":\""+digest(bytes)+"\",\"question\":\""+
                (photo?quote(question):"")+"\"}";
        Times t=new Times();
        t.id=id;t.ping=ping();
        if(encodingUs>=0 && actionUs>0)
            meta=meta.substring(0,meta.length()-1)+",\"encodingUs\":"+encodingUs+
                ",\"beforeSendUs\":"+(System.nanoTime()/1000-actionUs)+"}";
        if(photo)meta=meta.substring(0,meta.length()-1)+routeFields()+"}";
        byte[] header=meta.getBytes(StandardCharsets.UTF_8);
        long start=System.nanoTime();
        send(BEGIN,id,0,header);
        for(int i=0;i<bytes.length;i+=1024)
            write(DATA,id,seq++,bytes,i,Math.min(1024,bytes.length-i));
        send(END,id,seq,EMPTY);
        read(READY,id,0);
        t.ready=micros(start);
        if(photo){
            StringBuilder answer=new StringBuilder();
            for(int i=0;i<256;i++){
                String text=read(TEXT,id,i);
                if(text==null){t.done=micros(start);break;}
                if(t.first<0)t.first=micros(start);
                answer.append(text);
                if(reply!=null) reply.show(answer.toString());
            }
            if(t.done<0||t.first<0)throw new IOException("没有拿到完整回答");
        }
        ByteArrayOutputStream buffer=new ByteArrayOutputStream();
        DataOutputStream report=new DataOutputStream(buffer);
        report.writeLong(t.ping);report.writeLong(t.ready);report.writeLong(t.first);report.writeLong(t.done);
        send(RESULT,id,0,buffer.toByteArray());
        read(DONE,id,0);
        return t;
    }
}
