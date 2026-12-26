package campus.companion;
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;
import java.awt.image.BufferedImage;
import javax.imageio.ImageIO;

/** 仅供本机 TCP 回归。加速模式不模拟说话时长，不得用它估算蓝牙时延。 */
public final class QueueCheck {
    static String field(String json,String key){
        Matcher m=Pattern.compile("\""+key+"\"\\s*:\\s*\"([^\"]*)\"").matcher(json);
        if(!m.find())throw new AssertionError(json);
        return m.group(1);
    }
    static VoiceReplay replay(Path dir,String plan)throws Exception{
        String candidate=field(plan,"photos");
        String[] filenames=candidate.isEmpty()?new String[0]:candidate.split("\\|");
        byte[][] photos=new byte[filenames.length][];
        int[][] colors=new int[filenames.length][];
        int w=VoiceFrames.W,h=VoiceFrames.H;
        for(int n=0;n<filenames.length;n++){
            photos[n]=Files.readAllBytes(dir.resolve(filenames[n]));
            BufferedImage image=ImageIO.read(new ByteArrayInputStream(photos[n]));
            BufferedImage thumb=new BufferedImage(w,h,BufferedImage.TYPE_INT_RGB);
            java.awt.Graphics2D g=thumb.createGraphics();
            g.drawImage(image,0,0,w,h,null);g.dispose();
            colors[n]=thumb.getRGB(0,0,w,h,null,0,w);
        }
        return new VoiceReplay(Files.readAllBytes(dir.resolve(field(plan,"pcm"))),photos,colors);
    }
    public static void main(String[] args)throws Exception{
        Path dir=Paths.get(args[1]);
        try(Socket socket=new Socket("127.0.0.1",Integer.parseInt(args[0]))){
            socket.setTcpNoDelay(true);socket.setSoTimeout(60000);
            Link link=new Link(socket.getInputStream(),socket.getOutputStream());
            boolean extra=args[3].equals("extra");
            String hello=link.hello("{\"model\":\"Java 回环\",\"android\":\"test\",\"sdk\":22,\"queue\":1,\"app\":\"0.9.3\",\"frameCodec\":1,\"series\":1,\"routeChoice\":1,\"dialogue\":1,\"voiceControl\":1,\"roleTools\":1}");
            if(!hello.contains("queue"))throw new AssertionError("无法协商");
            link.synchronize();link.ping();link.route=0;
            String msg="{\"op\":\"start\",\"tier\":\""+args[3]+"\",\"voice\":"+extra+",\"role\":"+extra+",\"minutes\":0,\"assets\":\""+args[2]+"\"}";
            int done=0;
            while(true){
                String json=link.queue(msg);
                if(json.contains("\"finish\"")){
                    System.out.println(json);
                    int expected=extra?65:args[3].equals("short")?16:args[3].equals("full")?41:40;
                    if(done!=expected||!json.contains("队列结束"))throw new AssertionError("条数不足");
                    break;
                }
                String id=field(json,"id"),action=field(json,"action");
                String report="";
                if(action.equals("voice")){
                    VoiceReplay run=replay(dir,json);
                    run.run(link,new Mixed.Feed());
                    report=",\"targets\":"+run.targets+",\"actual\":"+run.actual+",\"selected\":"+run.selected+
                           ",\"origin\":"+run.origin+",\"release\":"+run.release;
                }else if(action.equals("checkRole")){
                    byte[] audio=link.roleCheck(false,Link.voicePrefs("","",100));
                    if(audio.length!=32000)throw new AssertionError("下行音频长度错误");
                    link.confirmSpeech(true,true);
                }else if(action.equals("test")){
                    for(int i=0;i<20;i++){
                        int rep=i/4+1;
                        link.transfer(Link.sample(Link.SIZES[(i+rep-1)%4],rep),rep,null,null);
                    }
                }else if(action.equals("compression")){
                    CompressionTrial.run(link,CompressionCheck::jpeg,(pos,text)->{},()->false);
                }else{
                    List<Mixed.Asset> rows=action.equals("window")?Mixed.windowPlan():Mixed.plan(Files.newInputStream(dir.resolve(action+".txt")));
                    for(Mixed.Asset a:rows){
                        byte[] jpeg=Files.readAllBytes(dir.resolve(a.photo+".jpg"));
                        byte[] pcm=Files.readAllBytes(dir.resolve(a.speech+".pcm"));
                        Mixed.Feed f=new Mixed.Feed();
                        if(args.length>4)Mixed.play(f,jpeg,pcm);
                        else{
                            f.image(jpeg);
                            for(int i=0;i<pcm.length;i+=640)f.pcm(Arrays.copyOfRange(pcm,i,i+640),Mixed.now());
                            f.end();
                        }
                        new Mixed(link,f,null).run(action,a.policy,a.photo+"_"+a.speech,a.rep,a.size,a.seconds,a.window);
                    }
                }
                done++;
                if(done%4==0)link.synchronize();
                msg="{\"op\":\"next\",\"id\":\""+id+"\",\"cancel\":false"+report+"}";
            }
        }
    }
}
