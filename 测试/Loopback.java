package campus.companion;

import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

/** 只在电脑上运行。复用手机原始封包代码，固定使用本机回环，不把结果写成手机数据。 */
public final class Loopback {
    public static void main(String[] args) throws Exception {
        int port=Integer.parseInt(args[0]);
        try(Socket socket=new Socket("127.0.0.1",port)){
            socket.setSoTimeout(160000);
            socket.setTcpNoDelay(true);
            Link link=new Link(socket.getInputStream(),socket.getOutputStream());
            link.hello("{\"model\":\"本机协议测试\",\"android\":\"开发样例\",\"sdk\":21,\"tts\":false}");
            link.ping();
            for(int rep=1;rep<=5;rep++){
                for(int i=0;i<4;i++) {
                    int size=Link.SIZES[(i+rep-1)%4];
                    Link.Times t=link.transfer(Link.sample(size,rep),rep,null,null);
                    if(t.ready<=0 || t.first!=-1)throw new AssertionError();
                }
            }
            String[] answer={""};
            Link.Times t=link.transfer(Files.readAllBytes(Paths.get(args[1])),0,
                    "蓝色盒子上的编号是多少？只回答数字。",text->answer[0]=text);
            if(t.done<t.first || t.first<t.ready || !answer[0].contains("27"))throw new AssertionError(answer[0]);
            System.out.println("bulk=20 answer="+answer[0]+" service="+Link.SERVICE);
        }
    }
}
