package campus.companion;

import java.net.Socket;
import java.nio.file.Files;
import java.nio.file.Paths;

/** 只核对数据，不打开录音设备或扬声器。 */
public final class SpeechCheck {
    static void verify(Link link,boolean check,boolean expect) throws Exception {
        byte[] pcm=link.speech(check);
        if((pcm.length>0)!=expect||(pcm.length&1)!=0)throw new AssertionError("PCM");
        link.confirmSpeech(check,pcm.length>0);
        link.ping();
    }
    public static void main(String[] args) throws Exception {
        try(Socket socket=new Socket("127.0.0.1",Integer.parseInt(args[0]))){
            socket.setSoTimeout(20000);
            socket.setTcpNoDelay(true);
            Link link=new Link(socket.getInputStream(),socket.getOutputStream());
            String config=link.hello("{\"model\":\"Java 回环\",\"android\":\"测试\",\"sdk\":22,\"replyAudio\":1}");
            if(!config.contains("replyAudio"))throw new AssertionError(config);
            verify(link,true,true);
            byte[] jpg=Files.readAllBytes(Paths.get(args[1]));
            link.transfer(jpg,0,"测试照片",null);
            verify(link,false,true);
            Mixed.Feed feed=new Mixed.Feed();
            Mixed.play(feed,jpg,new byte[640*10]);
            Mixed.Times t=new Mixed(link,feed,null).run("voice","D","live",0,0,0,4096);
            if(!t.failure.isEmpty()||t.response.isEmpty())throw new AssertionError("voice");
            verify(link,false,true);
            link.transfer(jpg,0,"合成失败",null);
            verify(link,false,false);
            link.transfer(jpg,0,"不朗读",null);
            link.ping();
        }
    }
}
