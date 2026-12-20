package campus.companion;

import android.Manifest;
import android.app.Activity;
import android.bluetooth.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.os.*;
import android.speech.tts.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.JSONObject;


/** 仅在前台监听所选电脑。试验回放只使用包内已冻结的输入。 */
@SuppressWarnings("deprecation")
public final class MainActivity extends MobileLayout {
    private final Handler main=new Handler(Looper.getMainLooper());
    private final List<BluetoothDevice> paired=new ArrayList<>();
    private CameraBuffer camera;
    private TextToSpeech tts;
    private boolean preview,active,busy,compressionReady,seriesReady;
    private boolean onlineConsent;
    private volatile boolean online;
    private volatile boolean ttsReady,readEnabled;
    private boolean computerVoice;
    private AudioTrack playing;
    private volatile Session session;
    private volatile Mixed.Feed current;
    private volatile boolean stop;
    private String task="";
    private boolean has(String permission){
        return Build.VERSION.SDK_INT<23 || checkSelfPermission(permission)==PackageManager.PERMISSION_GRANTED;
    }
    private boolean mayConnect(){return Build.VERSION.SDK_INT<31 || has(Manifest.permission.BLUETOOTH_CONNECT);}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        makePage();
        camera=new CameraBuffer(this,view,message->main.post(()->{stopCamera();status.setText(message);}));
        AdapterView.OnItemSelectedListener select=new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> v){}
            public void onItemSelected(AdapterView<?> v,View row,int index,long id){updateCamera();}
        };
        edge.setOnItemSelectedListener(select);interval.setOnItemSelectedListener(select);
        power.setOnClickListener(v->{
            if(!PowerMeter.onBattery(this)){
                powerInfo.setText("手机正在外接供电，请拔掉充电线，等几秒再点。");return;
            }
            new android.app.AlertDialog.Builder(this)
            .setTitle("多帧与能耗对照")
            .setMessage("请保持亮度和取景稳定。手机交替测量持续取景与同一组画面的问答，比较三种压缩方式，不录音、不外放。红米 3 电流更新较慢，建议长测。")
            .setPositiveButton("长测约 10 分钟",(d,i)->submit("longPower"))
            .setNeutralButton("短测约 2 分钟",(d,i)->submit("power")).setNegativeButton("取消",null).show();
        });
        for(int i=0;i<3;i++){
            final int index=i;
            tabs[i].setOnClickListener(v->{
                if(busy)return;
                mode=index;
                if(mode==2)stopCamera();
                layoutMode();refresh();page.smoothScrollTo(0,0);
                if(mode==1&&!preview)info.setText("打开相机，按住说话。向上滑动手指可取消。");
            });
        }
        wait.setOnClickListener(v->{if(session==null)startListening();else close("已断开，可重新等待连接");});
        bench.setOnClickListener(v->submit("test"));
        capture.setOnClickListener(v->toggleCamera());
        ask.setOnClickListener(v->submit("photo"));
        compression.setOnClickListener(v->submit("compression"));
        windows.setOnClickListener(v->submit("window"));
        transport.setOnClickListener(v->submit("transport"));
        pairedRun.setOnClickListener(v->{if(!online)submit("paired");});
        hold.setOnTouchListener(this::talk);
        hold.setOnClickListener(v->{
            if(!busy)submit("voice");else releaseVoice(false);
        });
        cancel.setOnClickListener(v->{
            stop=true;Mixed.Feed f=current;if(f!=null)f.cancel();
            focus.reset();cancel.setEnabled(false);
            if(task.equals("power"))powerInfo.setText("当前请求结束后停止。");
            if(mode==2)labInfo.setText("正在停止…");else info.setText("正在取消…");
        });
        speak.setOnCheckedChangeListener((v,checked)->{
            readEnabled=checked;
            if(!checked)stopSpeech();
            voiceOptions();
        });
        checkVoice.setOnClickListener(v->submit("checkVoice"));
        initVoice();layoutMode();refresh();
        new Thread(this::saveVersion,"DeviceVersion").start();
    }
    private void saveVersion(){
        try{
            File directory=getExternalFilesDir(null);
            if(directory==null)return;
            File report=new File(directory,"device.json");
            JSONObject meta=new JSONObject().put("model",Build.MODEL)
                .put("android",Build.VERSION.RELEASE).put("sdk",Build.VERSION.SDK_INT);
            try(FileOutputStream output=new FileOutputStream(report)){
                output.write(meta.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8));
            }
            if(Build.VERSION.SDK_INT<30)android.media.MediaScannerConnection.scanFile(this,
                    new String[]{report.getAbsolutePath()},new String[]{"application/json"},null);
        }catch(Exception ignored){}
    }
    private void initVoice(){
        try {
            tts=new TextToSpeech(this,code->main.post(()->{
                if(isDestroyed()||tts==null)return;
                try{
                    if(code==TextToSpeech.SUCCESS){
                        tts.setLanguage(Locale.SIMPLIFIED_CHINESE);
                        Set<Voice> voices=tts.getVoices();
                        if(voices!=null)for(Voice v:voices){
                            if("zh".equals(v.getLocale().getLanguage())&&!v.isNetworkConnectionRequired()
                                && (v.getFeatures()==null||!v.getFeatures().contains("notInstalled"))
                                && tts.setVoice(v)==TextToSpeech.SUCCESS){ttsReady=true;break;}
                        }
                    }
                }catch(RuntimeException ignored){}
                voiceOptions();
            }));
        }catch(RuntimeException ignored){voiceOptions();}
    }
    private void voiceOptions(){
        speak.setEnabled(ttsReady||computerVoice);
        checkVoice.setVisibility(computerVoice&&!ttsReady?View.VISIBLE:View.GONE);
        String route=ttsReady?"手机离线朗读":computerVoice?"电脑离线合成，蓝牙回传":null;
        voiceState.setText(route==null?(active?"两端均未找到离线音色，使用文字。":"连接电脑后检查离线朗读。"):
            route+(readEnabled?" · 使用媒体音量":" · 朗读已关闭"));
    }
    private void stopSpeech(){
        if(tts!=null)try{tts.stop();}catch(RuntimeException ignored){}
        if(playing!=null){playing.release();playing=null;}
    }
    private static AudioTrack loadAudio(byte[] pcm){
        if(pcm.length==0)return null;
        AudioTrack track=null;
        try{
            track=new AudioTrack(AudioManager.STREAM_MUSIC,16000,AudioFormat.CHANNEL_OUT_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,pcm.length,AudioTrack.MODE_STATIC);
            if(track.write(pcm,0,pcm.length)==pcm.length&&track.getState()==AudioTrack.STATE_INITIALIZED)
                return track;
        }catch(RuntimeException ignored){}
        if(track!=null)track.release();
        return null;
    }
    private void playAnswer(AudioTrack track,int bytes){
        stopSpeech();
        playing=track;
        try{
            track.play();
            voiceState.setText("正在朗读 · 取消勾选可立即停止");
            main.postDelayed(()->{
                if(playing==track){stopSpeech();voiceOptions();}
            },bytes/32+500L);
        }catch(RuntimeException e){stopSpeech();voiceState.setText("播放失败，保留文字回答。");}
    }
    @Override protected void onResume(){super.onResume();if(session==null)listDevices();}
    @Override protected void onStop(){
        close("已退出前台");stopCamera();sent.setImageDrawable(null);sent.setVisibility(View.GONE);
        super.onStop();
    }
    @Override protected void onDestroy(){
        stopSpeech();if(tts!=null){tts.shutdown();tts=null;}super.onDestroy();
    }

    private void enable(View v,boolean enabled){v.setEnabled(enabled);v.setAlpha(enabled?1f:.49f);}
    private void refresh(){
        boolean ready=active&&!busy;
        peers.setEnabled(session==null);
        pill.setText(active?"蓝牙已连接":session!=null?"等待中":"蓝牙未连接");
        pill.setTextColor(active?MINT:session!=null?BLUE:MUTED);
        pill.setBackground(surface(active?0xffd4f7ed:session!=null?SOFT:0xffe2e9f4,20));
        wait.setText(session!=null?"断开":mayConnect()?"等待电脑连接":"授权蓝牙");
        paint(wait,session==null?BLUE:SOFT,session==null?WHITE:BLUE,11);
        for(Button tab:tabs)tab.setEnabled(!busy);
        enable(bench,ready);enable(transport,ready);enable(pairedRun,ready&&!online);
        answerType.setText(!active?"模型回答":online?"Codex 在线回答":"本地回答");
        route.setText(active&&online?"画面和问题发给 Codex · 语音本机识别":"手机通过蓝牙连接电脑  ·  离开前台将断开");
        enable(compression,ready&&compressionReady);
        enable(windows,ready&&compressionReady);
        seriesBox.setVisibility(seriesReady?View.VISIBLE:View.GONE);
        for(Spinner s:new Spinner[]{frames,edge,interval,enhance})s.setEnabled(ready);
        power.setVisibility(mode==0&&!online?View.VISIBLE:View.GONE);
        powerInfo.setVisibility(power.getVisibility());
        enable(power,ready&&preview&&seriesReady&&!online);
        codec.setEnabled(ready&&compressionReady&&(!online||seriesReady));
        enable(ask,ready&&preview);enable(checkVoice,ready&&computerVoice);
        enable(hold,active&&preview&&(!busy||task.equals("voice")));
        if(!busy){
            hold.setText("按住说话");paint(hold,BLUE,WHITE,12);
            if(active&&progress.getProgress()==0)labInfo.setText(online?"Codex 模式不支持批量回放。测速和调度不调用模型。":"已连接，选择要运行的实验。");
        }
        cancel.setVisibility(busy&&!task.equals("photo")&&!task.equals("checkVoice")?View.VISIBLE:View.GONE);
        cancel.setEnabled(!stop);question.setEnabled(!busy);settings.setEnabled(!busy);
        policy.setEnabled(!busy);window.setEnabled(!busy);
        capture.setEnabled(!busy);capture.setText(preview?"关闭":"打开相机");
        capture.setContentDescription(preview?"关闭相机":"打开相机");
        focus.live=preview;focus.invalidate();
        if(session!=null||preview)getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }
    private void listDevices(){
        paired.clear();
        ArrayList<String> labels=new ArrayList<>();
        int selected=0;
        try{
            BluetoothAdapter adapter=BluetoothAdapter.getDefaultAdapter();
            if(!mayConnect())status.setText("允许访问附近设备后可读取配对列表。");
            else if(adapter==null||!adapter.isEnabled())status.setText("请先在系统中开启蓝牙，再返回这里。");
            else{
                for(BluetoothDevice d:adapter.getBondedDevices()){
                    String addr=d.getAddress();
                    String name=d.getName();
                    BluetoothClass kind=d.getBluetoothClass();
                    if(kind!=null && kind.getMajorDeviceClass()==BluetoothClass.Device.Major.COMPUTER)selected=paired.size();
                    labels.add((name==null?"已配对设备":name)+"   "+addr.substring(Math.max(0,addr.length()-5)));
                    paired.add(d);
                }
                status.setText(paired.isEmpty()?"请先在系统蓝牙设置中配对电脑，再回到这里。":"确认电脑名称，再点“等待电脑连接”。");
            }
        }catch(RuntimeException e){status.setText("蓝牙权限不可用，检查系统设置后重试");}
        if(labels.isEmpty())labels.add("尚未选中电脑");
        ArrayAdapter<String> a=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,labels);
        a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        peers.setAdapter(a);peers.setSelection(selected);refresh();
    }
    @Override public void onRequestPermissionsResult(int code,String[] p,int[] grants){
        super.onRequestPermissionsResult(code,p,grants);
        if(code==11)listDevices();
        if(code==13)info.setText(has(Manifest.permission.RECORD_AUDIO)?"已授权，请重新按住说话。":"未授权录音，仍可拍照提问。");
        if(code==12){
            if(has(Manifest.permission.CAMERA))toggleCamera();
            else status.setText("未授权相机，仍可进行传输检测。");
        }
    }
    private void updateCamera(){
        if(camera!=null)camera.configure(seriesReady?320*(1+edge.getSelectedItemPosition()):640,
             seriesReady?250<<Math.max(0,interval.getSelectedItemPosition()):500);
    }
    private void toggleCamera(){
        if(preview){stopCamera();return;}
        if(!has(Manifest.permission.CAMERA)){
            requestPermissions(new String[]{Manifest.permission.CAMERA},12);return;
        }
        info.setText(mode==1?"按住说话，松开发送。":"对准目标，稍等相机对焦后提问。");
        preview=true;view.setVisibility(View.VISIBLE);camera.start();refresh();
    }
    private void stopCamera(){
        if(session!=null)session.reference=null;
        preview=false;camera.stop();sent.setVisibility(View.GONE);view.setVisibility(View.GONE);refresh();
    }
    private void close(String message){
        Session prev=session;session=null;
        stop=true;if(current!=null)current.cancel();current=null;focus.reset();
        if(busy&&mode==2)labInfo.setText("已断开，实验停止。");
        if(busy&&mode!=2)info.setText("传输已停止，请重新连接。");
        if(prev!=null){prev.reference=null;prev.shutdown();}
        seriesReady=onlineConsent=compressionReady=false;codec.setSelection(0);camera.reset();updateCamera();
        active=busy=false;online=false;progress.setProgress(0);labInfo.setText("连接电脑后选择实验。");
        computerVoice=false;speak.setChecked(false);stopSpeech();voiceOptions();
        status.setText(message);refresh();
    }
    private void startListening(){
        if(!mayConnect()){requestPermissions(new String[]{Manifest.permission.BLUETOOTH_CONNECT},11);return;}
        int i=peers.getSelectedItemPosition();
        if(i<0 || i>=paired.size()){listDevices();return;}
        Session current=new Session(paired.get(i));session=current;
        status.setText("准备蓝牙服务…");refresh();current.start();
    }

    private static final class Job {
        final String kind,prompt,policy;
        final Bitmap image;
        final Mixed.Feed feed;
        final int window;
        int method,number,gap,adjust,trial;
        long press;
        List<FrameSeries.Shot<Bitmap>> shots;
        boolean read,viaComputer,longPower;
        FrameEncoder.Reference reference;
        volatile FrameEncoder.Packet encoded;
        Job(String k,Bitmap b,String p,Mixed.Feed f,int strategy,int index){
            kind=k;image=b;prompt=p;feed=f;
            policy="ABCD".substring(strategy,strategy+1);window=2048<<index;
        }
    }
    private boolean talk(View v,MotionEvent e){
        switch(e.getActionMasked()){
            case MotionEvent.ACTION_DOWN:
                if(!busy)submit("voice");
                if(busy)v.getParent().requestDisallowInterceptTouchEvent(true);
                return true;
            case MotionEvent.ACTION_MOVE:
                if(e.getY() < -dp(28))releaseVoice(true);
                return true;
            case MotionEvent.ACTION_CANCEL:case MotionEvent.ACTION_UP:
                v.getParent().requestDisallowInterceptTouchEvent(false);
                releaseVoice(e.getActionMasked()==MotionEvent.ACTION_CANCEL);
                return true;
        }
        return true;
    }
    private void releaseVoice(boolean aborted){
        Mixed.Feed f=current;
        if(f==null||!task.equals("voice")||f.release>=0)return;
        if(aborted){f.cancel();hold.setText("已取消");}
        else{f.release();hold.setText("正在识别…");info.setText("已松手，等待模型回答。");}
        paint(hold,SOFT,BLUE,12);focus.reset();
    }
    private static byte[] encode(Bitmap b)throws IOException{
        ByteArrayOutputStream data=new ByteArrayOutputStream();
        if(!b.compress(Bitmap.CompressFormat.JPEG,70,data))throw new IOException("JPEG 压缩失败");
        return data.toByteArray();
    }
    private static byte[] jpeg(int[] pixels,int w,int h)throws IOException{
        Bitmap bitmap=Bitmap.createBitmap(pixels,w,h,Bitmap.Config.ARGB_8888);
        try{return encode(bitmap);}finally{bitmap.recycle();}
    }
    private static byte[] prepare(Job job)throws IOException{
        if(job.shots!=null){
            long[] times=new long[job.shots.size()];
            for(int i=0;i<times.length;i++)times[i]=job.shots.get(i).at;
            int h=job.image.getHeight(),w=job.image.getWidth();
            return FrameSeries.encode(h,times,job.press,job.gap,job.method,job.adjust,job.trial,i->{
                int[] pixels=new int[w*h];
                job.shots.get(i).image.getPixels(pixels,0,w,0,0,w,h);
                return pixels;
            },MainActivity::jpeg);
        }
        if(job.method==0)return encode(job.image);
        int[] pixels=new int[480*640];
        job.image.getPixels(pixels,0,480,0,0,480,640);
        job.encoded=FrameEncoder.encode(pixels,job.method,job.number,job.reference,MainActivity::jpeg);
        return job.encoded.bytes;
    }
    private void submit(String action){
        boolean extended=action.equals("longPower");
        String kind=extended?"power":action;
        Session s=session;
        if(!active||busy||s==null)return;
        boolean measure=kind.equals("power");
        boolean voice=kind.equals("voice"),photo=kind.equals("photo")||measure;
        if(measure&&(online||!seriesReady))return;
        if(measure&&!PowerMeter.onBattery(this)){powerInfo.setText("请先拔掉充电线。");return;}
        if((voice||photo)&&online&&!onlineConsent){
            new android.app.AlertDialog.Builder(this).setTitle("确认使用 Codex")
                .setMessage("本次连接的画面与问题文字会经电脑发送至 Codex 在线处理。语音由电脑本地识别。确认后请重新提问。")
                .setPositiveButton("同意本次连接",(d,i)->{if(session==s)onlineConsent=true;})
                .setNegativeButton("取消",null).show();
            return;
        }
        if(voice&&!has(Manifest.permission.RECORD_AUDIO)){
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},13);return;
        }
        String prompt=question.getText().toString().trim();
        Bitmap image=(photo||voice)?camera.latest():null;
        if((photo||voice)&&(image==null||Mixed.now()-camera.frameAt>1200000)){
            info.setText("等待清晰的实时取景画面，请稍后再试。");return;
        }
        if(photo&&prompt.isEmpty()){info.setText("请输入问题或选择常用问法。");return;}
        long press=Mixed.now();
        List<FrameSeries.Shot<Bitmap>> shots=null;
        if(seriesReady&&(photo||voice)){
            int count=2+frames.getSelectedItemPosition();
            shots=camera.ring.select(count,camera.gap,press);
            if(shots.size()!=count){
                String text="正在缓冲，请保持取景 "+((count*camera.gap+999)/1000)+" 秒后重试。";
                info.setText(text);powerInfo.setText(text);return;
            }
        }
        stopSpeech();voiceOptions();
        stop=false;task=kind;busy=true;
        final Mixed.Feed f=voice?new Mixed.Feed():null;
        current=f;
        Job job=new Job(kind,image,prompt,f,policy.getSelectedItemPosition(),window.getSelectedItemPosition());
        if(kind.equals("checkVoice")){
            voiceState.setText("正在检测蓝牙回传和音频装载，不会播放。");
            refresh();s.jobs.offer(job);return;
        }
        if(photo||voice){
            job.longPower=extended;
            job.read=readEnabled&&!measure;
            job.shots=shots;job.press=press;job.gap=camera.gap;
            job.adjust=enhance.getSelectedItemPosition();
            if(measure)powerInfo.setText("准备测试，保持取景和亮度不变。");
            job.viaComputer=computerVoice&&!ttsReady;
            job.method=compressionReady&&(!online||seriesReady)?codec.getSelectedItemPosition():0;
            job.number=++s.sequence;
            if(s.reference!=null&&s.reference.fresh())job.reference=s.reference;
            s.reference=null;
            answer.setText("…");sent.setVisibility(View.GONE);info.setText("正在发送画面…");
        }else{
            progress.setMax(kind.equals("compression")?CompressionTrial.COUNT:kind.equals("test")||kind.equals("window")?20:kind.equals("paired")?100:80);
            progress.setProgress(0);labInfo.setText("正在准备测试素材…");
        }
        if(voice){
            f.live=true;f.frameAt=camera.frameAt;f.width=image.getWidth();f.height=image.getHeight();
            focus.recording=true;focus.invalidate();
            hold.setText("松开发送  ·  上滑取消");paint(hold,MINT,WHITE,12);
            info.setText("采集中，最长 15 秒。");
            new Recorder(f,(level,frames)->s.post(()->{
                if(current!=f||f.release>=0)return;
                focus.add(level);
                hold.setText(String.format(Locale.CHINA,"松开发送   %.1f 秒   上滑取消",frames/50.0));
            })).start();
            new Thread(()->{
                try{
                    byte[] jpeg=prepare(job);f.image(jpeg);
                    s.post(()->{if(current==f&&!f.cancelled)showThumb(job);});
                }catch(Exception ex){f.fail("画面压缩失败");}
            },"EncodePreview").start();
            main.postDelayed(()->{if(f==current){releaseVoice(false);focus.reset();}},15000);
        }
        refresh();s.jobs.offer(job);
    }
    private void showThumb(Job job){
        sent.setImageBitmap(job.image);sent.setVisibility(View.VISIBLE);
        sent.setContentDescription("本次取景原图，重建效果见电脑端");
    }
    private void speakAnswer(){
        if(speak.isChecked()&&ttsReady&&tts!=null){
            try{
                if(tts.speak(answer.getText().toString(),TextToSpeech.QUEUE_FLUSH,null,"reply")==TextToSpeech.ERROR)
                    voiceState.setText("朗读失败，保留文字回答。");
            }catch(Exception ex){voiceState.setText("朗读失败，保留文字回答。");}
        }
    }
    private final class Session extends Thread {
        final BluetoothDevice allowed;
        int sequence;
        FrameEncoder.Reference reference;
        private String confirm(Job job){
            if(job.shots!=null)return job.shots.size()+" 帧 · "+job.image.getHeight()+"px   ";
            if(job.encoded==null)return "";
            reference=job.encoded.reference;
            final int id=reference.id;
            if(job.encoded.type==FrameEncoder.KEY)main.postDelayed(()->{
                if(reference!=null&&reference.id==id)reference=null;
            },30000);
            return FrameEncoder.TYPES[job.encoded.type]+"   ";
        }
        final LinkedBlockingQueue<Job> jobs=new LinkedBlockingQueue<>();
        volatile BluetoothServerSocket server;
        volatile BluetoothSocket peer;
        Session(BluetoothDevice device){super("CompanionBluetooth");allowed=device;}
        void post(Runnable action){main.post(()->{if(session==this)action.run();});}
        void shutdown(){
            interrupt();
            try{if(server!=null)server.close();}catch(Exception ignored){}
            try{if(peer!=null)peer.close();}catch(Exception ignored){}
        }
        final Runnable timeout=()->{if(session==this)close("电脑回应超时，请重新连接。");};
        private void arm(long millis){main.removeCallbacks(timeout);main.postDelayed(timeout,millis);}
        @Override public void run(){
            try{
                server=BluetoothAdapter.getDefaultAdapter().listenUsingRfcommWithServiceRecord("Companion Test",Link.SERVICE);
                post(()->status.setText("请在电脑端选择本机并连接。"));
                while(session==this){
                    peer=server.accept();
                    if(allowed.equals(peer.getRemoteDevice()))break;
                    peer.close();
                }
                if(session!=this)return;
                server.close();server=null;
                Link link=new Link(peer.getInputStream(),peer.getOutputStream());
                arm(18000);
                String routeInfo=link.hello(new JSONObject().put("model",Build.MODEL).put("android",Build.VERSION.RELEASE)
                        .put("sdk",Build.VERSION.SDK_INT).put("frameCodec",1).put("tts",ttsReady).put("replyAudio",1).put("series",1).put("codex",1).toString());
                JSONObject policy=routeInfo.isEmpty()?new JSONObject():new JSONObject(routeInfo);
                if(policy.optBoolean("api",false))throw new IOException("请在电脑端使用本地模型或升级至 Codex 版本");
                final boolean api=policy.optInt("codex",0)==1;
                final boolean series=policy.optInt("series",0)==1;
                if(series)link.synchronize();
                long ping=link.ping();main.removeCallbacks(timeout);
                post(()->{
                    seriesReady=series;camera.reset();updateCamera();
                    compressionReady=policy.optInt("frameCodec",0)==1;
                    if(series)codec.setSelection(FrameEncoder.ADAPTIVE);
                    online=api;active=true;
                    computerVoice=policy.optInt("replyAudio",0)==1;
                    voiceOptions();
                    status.setText(api?"Codex 在线 · 画面和问题将上传。":
                            String.format(Locale.CHINA,"本地推理 · 往返 %.1f ms",ping/1000.0)+(series?(link.aligned?String.format(Locale.CHINA," · 对时 ±%.1f ms",link.clockRadius):" · 对时待复核"):""));
                    refresh();
                });
                while(session==this){
                    Job job=jobs.poll(12,TimeUnit.SECONDS);
                    if(session!=this)break;
                    if(series && System.nanoTime()-link.syncedAt>50000000000L){
                        arm(30000);link.synchronize();main.removeCallbacks(timeout);
                    }
                    if(job==null){arm(18000);link.ping();main.removeCallbacks(timeout);continue;}
                    if(job.kind.equals("checkVoice"))receiveSpeech(link,true);
                    else if(job.kind.equals("power"))runPower(link,job);
                    else if(job.kind.equals("test"))runTest(link);
                    else if(job.kind.equals("photo"))runPhoto(link,job);
                    else if(job.kind.equals("voice"))runVoice(link,job);
                    else if(job.kind.equals("compression"))runCompression(link);
                    else runPlan(link,job.kind);
                    main.removeCallbacks(timeout);
                    post(()->{busy=false;current=null;focus.reset();refresh();});
                }
            }catch(Exception e){
                String why=e.getMessage();
                post(()->close("连接结束，请重新等待。"+(why==null?"":why)));
            }finally{main.removeCallbacks(timeout);shutdown();}
        }

        private void runTest(Link link)throws IOException {
            for(int n=0;n<20;n++){
                if(stop||session!=this){post(()->labInfo.setText("测速已停止"));return;}
                arm(45000);
                int rep=n/4+1,size=Link.SIZES[(n+rep-1)%4];
                Link.Times t=link.transfer(Link.sample(size,rep),rep,null,null);
                final int pos=n+1;
                String msg=String.format(Locale.CHINA,"已核对 %d / 20   ·   %d KiB   ·   %.1f ms",pos,size,t.ready/1000.0);
                post(()->{progress.setProgress(pos);labInfo.setText(msg);});
            }
            post(()->labInfo.setText("20 轮数据均已核对，详细结果见电脑。"));
        }
        private void readAnswer(Link link,Job job)throws IOException{
            if(!job.read||!readEnabled||stop||session!=this)return;
            if(!job.viaComputer){post(()->{if(!stop)speakAnswer();});return;}
            post(()->{if(readEnabled)voiceState.setText("正在接收电脑合成的语音…");});
            receiveSpeech(link,false);
        }
        private void receiveSpeech(Link link,boolean check)throws IOException{
            arm(45000);
            long start=Mixed.now();
            byte[] pcm=link.speech(check);
            AudioTrack track=loadAudio(pcm);
            boolean loaded=track!=null;
            if(check||!loaded){
                if(loaded)track.release();
                link.confirmSpeech(check,loaded);
                post(()->voiceState.setText(loaded?"静音检测通过 · 已装载语音，未播放。":"无法装载语音，保留文字回答。"));
                return;
            }
            final int bytes=pcm.length;
            CountDownLatch processed=new CountDownLatch(1);
            long[] delay={-1};
            main.post(()->{
                try{
                    if(session!=this||!readEnabled||stop){
                        track.release();
                        if(session==this)voiceOptions();
                    }else{
                        playAnswer(track,bytes);
                        if(playing==track)delay[0]=Mixed.now()-start;
                    }
                }finally{processed.countDown();}
            });
            try{
                if(!processed.await(5,TimeUnit.SECONDS))throw new IOException("播放器响应超时");
            }catch(InterruptedException ex){throw new IOException("播放已取消");}
            if(link.syncedAt>0)link.confirmPlayback(delay[0]);
            else link.confirmSpeech(false,true);
        }
        private void runPhoto(Link link,Job job)throws IOException{
            arm(180000);
            long encoding=Mixed.now();
            byte[] bytes=prepare(job);
            long encodingUs=Mixed.now()-encoding;
            post(()->{showThumb(job);info.setText("正在等待模型回答…");});
            Link.Times t=link.transfer(bytes,0,job.prompt,text->post(()->answer.setText(text)),encodingUs,job.press);
            String msg=String.format(Locale.CHINA,"%.1f KiB    收齐 %.0f ms    首字 %.0f ms",bytes.length/1024.0,t.ready/1000.0,t.first/1000.0);
            post(()->info.setText(confirm(job)+msg));
            readAnswer(link,job);
        }
        private void runVoice(Link link,Job job)throws Exception{
            arm(185000);Mixed.Feed f=job.feed;
            Mixed.Times t=new Mixed(link,f,new Mixed.Listen(){
                public void text(String value){post(()->{if(!f.cancelled)answer.setText(value);});}
                public void progress(int a,int b){}
            }).run("voice",job.policy,"live",0,0,0,job.window);
            post(()->{
                if(!t.failure.isEmpty()){
                    answer.setText(t.failure);info.setText("可以再按住说话。");return;
                }
                info.setText(confirm(job)+String.format(Locale.CHINA,"%s    语音 %.1f 秒    松手至首字 %.0f ms",job.policy,t.frames/50.0,t.first/1000.0));
            });
            if(t.failure.isEmpty()&&!f.cancelled)readAnswer(link,job);
        }
        private void runPower(Link link,Job job)throws Exception{
            PowerMeter meter=new PowerMeter(MainActivity.this);
            long run=Mixed.now();
            int seconds=job.longPower?100:15;
            post(()->{showThumb(job);info.setText("固定同一组画面，正在预热…");});
            arm(185000);
            job.trial=2;job.method=0;
            link.transfer(prepare(job),0,job.prompt,null);
            job.trial=1;
            for(int part=0;part<6&&!stop;part++){
                int pair=part/2+1;
                boolean load=(part%2==1)^(pair==2);
                final String msg="第 "+(part+1)+" / 6 段 · "+(load?"多帧问答":"持续取景")+" · "+seconds+" 秒";
                post(()->{powerInfo.setText(msg);info.setText(msg);});
                arm(185000);
                if(System.nanoTime()-link.syncedAt>35000000000L)link.synchronize();
                Thread.sleep(2000);
                if(stop)break;
                int first=0,count=0;
                meter.begin();
                try{
                    if(!load){
                        for(int i=0;i<seconds*4&&!stop;i++){
                            Thread.sleep(250);
                            if((i+1)%40==0){
                                link.ping();
                                final int left=seconds-(i+1)/4;
                                post(()->powerInfo.setText(msg+" · 剩 "+left+" 秒"));
                            }
                        }
                    }else{
                        long since=Mixed.now();
                        do{
                            for(int m=0;m<3&&!stop;m++){
                                arm(185000);
                                job.method=(pair-1+m+(count-m)/3)%3;
                                String item=msg+" · "+FrameEncoder.METHODS[job.method];
                                post(()->powerInfo.setText(item));
                                long started=Mixed.now();
                                byte[] bytes=prepare(job);
                                Link.Times t=link.transfer(bytes,0,job.prompt,text->post(()->answer.setText(text)),Mixed.now()-started,started);
                                if(first==0)first=t.id;
                                count++;
                            }
                        }while(!stop&&count<(job.longPower?300:15)&&(count<6||Mixed.now()-since<(job.longPower?100000000L:14000000L)));
                    }
                    if(!stop)meter.finish(link,run,pair,load,first,count);
                }finally{meter.stop();}
            }
            if(!stop)link.synchronize();
            post(()->{
                String message=stop?"已停止，未完成的对照不计。":"测量结束，请在电脑「数据审计」核对电池读数。";
                powerInfo.setText(message);info.setText(message);
            });
        }
        private void runCompression(Link link)throws IOException{
            int count=CompressionTrial.run(link,MainActivity::jpeg,(pos,message)->{
                arm(45000);
                post(()->{
                    progress.setProgress(pos);
                    labInfo.setText((pos+1)+" / "+CompressionTrial.COUNT+"    "+message);
                });
            },()->stop||session!=this);
            post(()->{
                progress.setProgress(count);
                labInfo.setText(count==CompressionTrial.COUNT?"压缩实验完成，在电脑端打开「数据审计」。":"已停止，本组数据不进入汇总。");
            });
        }
        private void runPlan(Link link,String kind)throws Exception{
            List<Mixed.Asset> rows=kind.equals("window")?Mixed.windowPlan():Mixed.plan(getAssets().open(kind+".txt"));
            int pos=0,failed=0;
            for(Mixed.Asset a:rows){
                if(stop||session!=this)break;
                arm(185000);
                final int index=pos+1;
                post(()->labInfo.setText("第 "+index+" / "+rows.size()+" 轮     策略 "+a.policy+"   ·   "+a.photo));
                byte[] jpg=Mixed.load(getAssets().open(a.photo+".jpg"));
                byte[] pcm=Mixed.load(getAssets().open(a.speech+".pcm"));
                Mixed.Feed f=new Mixed.Feed();current=f;
                if(stop||session!=this)break;
                Mixed.play(f,jpg,pcm);
                Mixed.Times t=new Mixed(link,f,null).run(kind,a.policy,a.photo+"_"+a.speech,a.rep,a.size,a.seconds,kind.equals("window")?a.window:4096);
                if(f.cancelled)break;
                if(!t.failure.isEmpty()){
                    failed++;
                    if(online){
                        post(()->labInfo.setText("回放已停止。"+t.failure));return;
                    }
                }
                pos++;
                post(()->progress.setProgress(index));
            }
            String msg=(stop?"已停止":"已结束")+"   "+pos+" / "+rows.size()+" 轮，失败 "+failed+" 轮。详情见电脑记录。";
            post(()->labInfo.setText(msg));
        }
    }
}
