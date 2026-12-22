package campus.companion;
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VoiceCheck {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    static VoiceFrames.Candidate frame(long at,int color,byte[] image){
        int[] g=new int[VoiceFrames.W*VoiceFrames.H];
        for(int i=0;i<g.length;i++)g[i]=color+(i%2==0?10:0);
        return new VoiceFrames.Candidate(at,g,image);
    }
    static void selection(){
        VoiceFrames still=new VoiceFrames(),change=new VoiceFrames(),blur=new VoiceFrames();
        for(int i=0;i<75;i++){
            long t=100000L+i*200000L;
            still.add(frame(t,35+i%4,new byte[]{1}));
            change.add(frame(t,(i>=20&&i<=50)?160:20,new byte[]{2}));
            blur.add(frame(t,i==30?150:40,new byte[]{3}));
        }
        check(still.select().size()==1,"静止画面未合并");
        check(blur.select().size()==1,"未排除过渡帧");
        List<VoiceFrames.Candidate> chosen=change.select();
        check(chosen.size()==3&&chosen.get(0).at==100000L&&chosen.get(2).at>14000000L,"长录音 A/B/A 顺序异常");
        VoiceFrames color=new VoiceFrames(),local=new VoiceFrames(),noise=new VoiceFrames(),opening=new VoiceFrames();
        for(int i=0;i<84;i++){
            long time=100000L+180000L*i;
            boolean changed=i>=23&&i<=57;
            int[] pixels=new int[VoiceFrames.W*VoiceFrames.H];
            Arrays.fill(pixels,changed?0x007600:0xe60000); // 灰度同为 69
            color.add(VoiceFrames.Candidate.fromRgb(time,pixels,new byte[]{1}));
            int[] part=new int[pixels.length],spot=new int[pixels.length];
            if(changed){
                for(int y=10;y<14;y++)for(int x=7;x<11;x++)part[y*VoiceFrames.W+x]=0xffffff;
                spot[11*VoiceFrames.W+8]=0xffffff;
            }
            local.add(VoiceFrames.Candidate.fromRgb(time,part,new byte[]{1}));
            noise.add(VoiceFrames.Candidate.fromRgb(time,spot,new byte[]{1}));
            opening.add(i==0?new VoiceFrames.Candidate(time,new int[pixels.length],new byte[]{1}):
                    frame(time,i<30?80:170,new byte[]{2}));
        }
        check(color.select().size()==3&&local.select().size()==3,"等亮变色或局部变化未保留");
        check(noise.select().size()==1,"单像素噪点误判");
        check(opening.select().get(0).jpeg[0]==2,"未更换模糊首帧");
        Mixed.Feed sample=new Mixed.Feed();sample.release=sample.start+500000;
        Mixed.AudioOrigin clock=new Mixed.AudioOrigin(sample.start);
        clock.read(sample.start+31000,320);clock.read(sample.start+49000,640);clock.apply(sample);
        check(sample.origin==sample.start+9000&&sample.originSource.equals("read"),"旧手机时间回推错误");
        clock.timestamp((sample.start+27000)*1000,320,sample.start+31000);clock.apply(sample);
        check(sample.origin==sample.start+7000&&sample.originSource.equals("timestamp"),"采样时间戳回推错误");
        clock.timestamp((sample.start+3000000)*1000,320,sample.release);clock.apply(sample);
        check(sample.origin==sample.start+7000,"接受了异常采样时间");
    }
    static final class Report implements Mixed.Listen {
        Mixed.Feed feed;int closed;
        public void form(int token,String json){
            check(!json.contains("internal-id")&&json.contains("哪个版本")&&json.contains("测试版"),"追问内容不符");
            Mixed.Feed draft=new Mixed.Feed();
            for(int j=0;j<13;j++)draft.pcm(new byte[640],Mixed.now());
            draft.end();
            check(feed.dictate(token,0,draft),"录音草稿未发出");
        }
        public void draft(int token,int index,String text){
            check(index==0&&text.contains("故事"),"未收到可编辑的转写草稿");
            check(feed.answer(token,"[\"测试版\"]"),"提交失败");
        }
        public void closeForm(int token){
            check(!feed.answer(token,"[\"旧答复\"]"),"过期追问仍可提交");closed++;
        }
        int clips,notices,answers,ends,bytes,plans,alerts,profiles;
        public void plan(String value){plans++;}
        public void alert(String value){alerts++;}
        public void profile(String voice,String butler){if(!voice.isEmpty()&&!butler.isEmpty())profiles++;}
        public void text(String value){}
        public void progress(int a,int b){}
        public void audio(boolean progress,byte[] pcm){if(!progress)clips++;bytes+=pcm.length;}
        public void status(String message){notices++;}
        public void firstAnswer(){answers++;}
        public void finishedText(){ends++;}
    }
    public static void main(String[] args)throws Exception{
        selection();
        Path dir=Paths.get(args[1]);boolean real=args.length>2;
        try(Socket sock=new Socket("127.0.0.1",Integer.parseInt(args[0]))){
            sock.setSoTimeout(195000);sock.setTcpNoDelay(true);
            Link link=new Link(sock.getInputStream(),sock.getOutputStream());
            String offered=link.hello("{\"model\":\"Java 回环\",\"sdk\":22,\"android\":\"test\",\"routeChoice\":1,\"dialogue\":1,\"voiceControl\":1,\"series\":1,\"roleTools\":1,\"phoneInput\":1}");
            check(offered.contains("dialogue")&&offered.contains("voiceControl")&&offered.contains("roleTools"),"未协商成功");
            check(offered.contains("phoneInput")!=real,"手机追问协商错误");
            String preferred=Link.voicePrefs("九条裟罗","戴因斯雷布",110);
            check(Link.voicePrefs("","",0).equals("{}"),"跟随默认音色时不应传固定值");
            for(boolean butler:new boolean[]{false,true}){
                link.warmRole(butler,preferred);
                byte[] clip=link.roleCheck(butler,preferred);
                check(clip.length>0&&clip.length%2==0,"角色静音检测未收齐或校验失败");
                link.confirmSpeech(true,true);link.ping();
                System.out.println("check "+(butler?"butler":"normal")+" bytes="+clip.length);
            }
            final byte[] jpg=Files.readAllBytes(dir.resolve("q01.jpg"));
            final byte[] other=Files.readAllBytes(dir.resolve("q02.jpg"));
            link.route=0;
            link.transfer(jpg,0,"这是什么？",null);
            byte[] utterance=link.photoSpeech(preferred);
            check(utterance.length>0,"拍照回答未按角色传回");
            link.confirmPlayback(100000);
            System.out.println("photo bytes="+utterance.length);
            for(String name:(real?new String[]{"chat","jarvis","picture"}:new String[]{"chat","picture","jarvis","task","cancel","mute","chat"})){
                Mixed.Feed f=new Mixed.Feed();Report listener=new Report();
                f.dialogue=true;f.entry=name.equals("task")?"task":name.equals("jarvis")?"jarvis":"chat";
                listener.feed=f;f.phoneInput=f.entry.equals("task");
                if(!real&&(name.equals("task")||name.equals("jarvis")))f.voicePrefs=preferred;
                link.route=f.entry.equals("task")?1:0;
                f.picture=name.equals("picture");f.read=true;f.origin=f.start;
                byte[] pcm=real?Files.readAllBytes(name.equals("picture")?dir.resolve("q01.pcm"):Paths.get(args[2]).resolve(name+".pcm")):new byte[640*12];
                Thread mic=new Thread(()->{
                    try{
                        f.origin=Mixed.now();
                        for(int i=0;i<pcm.length;i+=640){
                            long delay=f.origin+(1+i/640)*20000L-Mixed.now();
                            if(delay>0)java.util.concurrent.TimeUnit.MICROSECONDS.sleep(delay);
                            f.pcm(Arrays.copyOfRange(pcm,i,i+640),Mixed.now());
                            if(i==640*2&&name.equals("mute"))f.mute();
                            if(i==640*4&&name.equals("cancel")){f.cancel();return;}
                        }
                        f.end();
                        if(f.picture){
                            VoiceFrames frames=new VoiceFrames();
                            frames.add(frame(f.start-100000,15,jpg));
                            frames.add(frame(f.start+60000,160,other));
                            frames.add(frame(f.start+100000,160,other));
                            frames.add(frame(f.release-45000,15,jpg));
                            frames.add(frame(f.release-20000,15,jpg));
                            f.image(frames.pack(640,f.start,f.origin,f.release));
                        }
                    }catch(Exception e){f.fail(e.toString());}
                });
                mic.start();
                Mixed.Times times=new Mixed(link,f,listener).run("voice","D","live",0,0,0,4096);
                mic.join();
                if(name.equals("cancel"))check(f.cancelled&&!times.failure.isEmpty(),"取消无效");
                else{
                    check(times.failure.isEmpty(),times.failure);
                    check(listener.answers==1&&listener.ends==1&&!times.response.isEmpty(),"正文结束不完整");
                    check(f.picture?times.bytes>0:times.bytes==0,"画面数量异常");
                    if(name.equals("mute"))check(listener.clips==0,"静音无效");
                    else check(listener.clips>0,"没有完整的正文音频");
                    check(listener.profiles==1,"缺少本轮音色");
                    if(name.equals("task"))check(listener.notices>=1&&listener.plans==1&&listener.alerts==2&&listener.closed==1,"缺少计划、追问或审批进度");
                }
                link.ping();
                String summary=name+" frames="+times.frames+" image="+times.bytes+" clips="+listener.clips+" pcm="+listener.bytes+" text="+times.response;
                System.out.write((summary+"\n").getBytes(java.nio.charset.StandardCharsets.UTF_8));System.out.flush();
            }
        }
    }
}
