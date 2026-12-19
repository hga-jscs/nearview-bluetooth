package campus.companion;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.Locale;
import java.util.UUID;

/** 一个工作线程独占 RFCOMM 读写。标准 JDK 也能运行同一段传输代码。 */
final class Link {
    static final UUID SERVICE=UUID.fromString("a5f16b86-23d2-4a1e-90ba-e1a68374bd26");
    static final int HELLO=1, PING=2, PONG=3, BEGIN=4, DATA=5, END=6, READY=7,
        TEXT=8, DONE=9, ERROR=10, RESULT=11;
    static final byte[] EMPTY=new byte[0];
    static final int[] SIZES={10,40,80,160};
    final DataInputStream in;
    private final DataOutputStream out;
    private int lastId=0;
    int nextId(){return ++lastId;}

    interface Reply { void show(String value); }
    static final class Times {
        long ping, ready, first=-1, done=-1;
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
        if(in.readUnsignedShort()!=0x5651||in.readUnsignedByte()!=1)throw new IOException("消息版本不一致");
        int kind=in.readUnsignedByte(),req=in.readInt(),number=in.readInt(),length=in.readInt();
        if(req!=id||length<0||length>16384)throw new IOException("收到无效的回答编号或长度");
        byte[] bytes=new byte[length];in.readFully(bytes);
        String value=new String(bytes,StandardCharsets.UTF_8);
        if(kind==ERROR) throw new IOException(value);
        if(number!=seq)throw new IOException("回复序号错误");
        if(expected==TEXT && kind==DONE)return null;
        if(kind!=expected || (kind==TEXT && length==0))throw new IOException("响应类型错误");
        return value;
    }
    String hello(String meta) throws IOException {
        send(HELLO,0,0,meta.getBytes(StandardCharsets.UTF_8)); return read(READY,0,0);
    }
    private static long micros(long start){return (System.nanoTime()-start)/1000;}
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
        if(bytes.length<1||bytes.length>2097152)throw new IOException("图片超过 2 MiB 或文件为空");
        int id=++lastId,seq=0;
        boolean photo=question!=null;
        String meta="{\"kind\":\""+(photo?"image":"bulk")+"\",\"length\":"+bytes.length+
                ",\"repeat\":"+repeat+",\"sha256\":\""+digest(bytes)+"\",\"question\":\""+
                (photo?quote(question):"")+"\"}";
        byte[] header=meta.getBytes(StandardCharsets.UTF_8);
        Times t=new Times();
        t.ping=ping();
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
