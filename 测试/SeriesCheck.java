package campus.companion;
import java.io.*;
import java.net.*;
import java.util.*;
import java.nio.charset.StandardCharsets;

public class SeriesCheck {
    private static void check(boolean valid){if(!valid)throw new AssertionError();}
    static int[] sample(int edge,int index){
        int[] base=CompressionTrial.source(1,index);
        int w=edge*3/4;
        int[] pixels=new int[edge*w];
        for(int i=0;i<pixels.length;i++)pixels[i]=base[(i/w*640/edge)*480+(i%w)*480/w];
        return pixels;
    }
    public static void main(String[] args)throws Exception{
        FrameSeries.Ring<Integer> ring=new FrameSeries.Ring<>();
        check(ring.select(3,500,1400000).isEmpty());
        for(int i=1;i<=40;i++)ring.add(i,i*250000L);
        List<FrameSeries.Shot<Integer>> a=ring.select(3,500,10000000L);
        check(ring.frames.size()<=10&&a.size()==3&&a.get(0).image==36&&a.get(2).image==40);
        check(ring.select(3,500,13000000L).isEmpty());
        try(Socket socket=new Socket("127.0.0.1",Integer.parseInt(args[0]))){
            socket.setSoTimeout(110000);socket.setTcpNoDelay(true);
            Link link=new Link(socket.getInputStream(),socket.getOutputStream());
            String config=link.hello("{\"model\":\"Java 回环\",\"android\":\"test\",\"sdk\":22,\"series\":1,\"frameCodec\":1,\"codex\":1}");
            check(config.contains("series"));
            link.synchronize();
            for(int edge:new int[]{320,640,960}){
                for(int method=0;method<3;method++){
                    long now=Mixed.now();
                    byte[] data=FrameSeries.encode(edge,new long[]{now-1000000,now-500000,now},now,500,method,
                          (method+1)%3,0,i->sample(edge,i),CompressionCheck::jpeg);
                    String[] reply={""};
                    link.transfer(data,0,"最后一张图中央的长方形是什么颜色？只回答颜色。",text->reply[0]=text,Mixed.now()-now,now);
                    check(!reply[0].isEmpty());
                    System.out.println(edge+" "+method+" "+data.length+" "+reply[0]);
                    if(args.length>1&&args[1].equals("once"))return;
                    if(method==2&&edge==640){
                        Mixed.Feed f=new Mixed.Feed();
                        Mixed.play(f,data,new byte[640*8]);
                        Mixed.Times t=new Mixed(link,f,null).run("voice","D","live",0,0,0,4096);
                        check(t.failure.isEmpty()&&!t.response.isEmpty());
                    }
                }
                link.synchronize();
            }
            link.ping();
        }
    }
}
