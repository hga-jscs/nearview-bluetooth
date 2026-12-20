package campus.companion;
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class ReplayCheck {
    public static void main(String[] args)throws Exception{
        Path dir=Paths.get(args[1]);
        try(Socket sock=new Socket(InetAddress.getByName("127.0.0.1"),Integer.parseInt(args[0]))){
            sock.setTcpNoDelay(true);sock.setSoTimeout(180000);
            Link link=new Link(sock.getInputStream(),sock.getOutputStream());
            link.hello("{\"model\":\"Java 回环\",\"android\":\"test\",\"sdk\":22,\"frameCodec\":1}");
            String mode=args[2];
            int limit=Integer.parseInt(args[3]),n=0;
            for(Mixed.Asset a:(mode.equals("window")?Mixed.windowPlan():Mixed.plan(Files.newInputStream(dir.resolve(mode+".txt"))))){
                byte[] pic=Files.readAllBytes(dir.resolve(a.photo+".jpg"));
                byte[] raw=Files.readAllBytes(dir.resolve(a.speech+".pcm"));
                Mixed.Feed feed=new Mixed.Feed();
                Mixed.play(feed,pic,raw);
                Mixed.Times t=new Mixed(link,feed,null).run(mode,a.policy,a.photo+"_"+a.speech,a.rep,a.size,a.seconds,a.window);
                if((a.policy.equals("D")&&t.peak>a.window)||(a.policy.equals("A")&&t.early!=0))throw new AssertionError("scheduler");
                System.out.println((++n)+" "+a.policy+" "+t.frames+" "+t.bytes+" "+t.ready+" "+t.response+" "+t.failure);
                if(n==limit)break;
            }
            if(args.length>4){
                Mixed.Feed f=new Mixed.Feed();f.cancel();
                Mixed.Times stopped=new Mixed(link,f,null).run("voice","D","live",0,0,0,4096);
                if(stopped.failure.isEmpty())throw new AssertionError();
                link.ping();System.out.println("cancel + ping OK");
            }
        }
    }
}
