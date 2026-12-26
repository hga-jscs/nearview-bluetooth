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
    private boolean taskAllowed,taskConfirmed,sendFresh,segments,taskWrite,taskSearch,voiceControl;
    private boolean roleTools,phoneInput;
    private TaskQuestions questions;
    private void dismissQuestions(){
        if(questions!=null){questions.dismiss();questions=null;}
    }
    private int warmGeneration;
    private String normalRole="",butlerRole="";
    private volatile SegmentPlayer stream;
    private boolean onlineConsent,chooseModel,manualModel;
    private int service,availableModels=1;
    private String apiName="";
    private volatile boolean online;
    private volatile boolean ttsReady,readEnabled;
    private boolean computerVoice,naturalVoice;
    private OfflineVoice bank;
    private int speechGeneration;
    private volatile int phoneFormats;
    private AudioTrack playing;
    private volatile Session session;
    private volatile Mixed.Feed current;
    private volatile boolean stop;
    private String task="";
    private boolean queueReady;
    private String queueSetup;
    private volatile String queueLabel="";
    private boolean has(String permission){
        return Build.VERSION.SDK_INT<23 || checkSelfPermission(permission)==PackageManager.PERMISSION_GRANTED;
    }
    private boolean mayConnect(){return Build.VERSION.SDK_INT<31 || has(Manifest.permission.BLUETOOTH_CONNECT);}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        makePage();
        camera=new CameraBuffer(this,view,message->main.post(()->{stopCamera();cameraMessage(message);}));
        AdapterView.OnItemSelectedListener select=new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> v){}
            public void onItemSelected(AdapterView<?> v,View row,int index,long id){
                updateCamera();syncOptions();
            }
        };
        edge.setOnItemSelectedListener(select);interval.setOnItemSelectedListener(select);
        frames.setOnItemSelectedListener(select);codec.setOnItemSelectedListener(select);
        modelMode.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> v){}
            public void onItemSelected(AdapterView<?> v,View row,int index,long id){
                if(service!=index){
                    manualModel=true;service=index;onlineConsent=false;refresh();
                }
            }
        });
        voiceMode.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> v){}
            public void onItemSelected(AdapterView<?> v,View row,int index,long id){
                stopSpeech();voiceOptions();
            }
        });
        new Thread(()->{
            int[] formats=new int[3];
            for(int i=0;i<3;i++)formats[i]=VideoEncoder.support(320*(i+1));
            phoneFormats=formats[1];
            main.post(()->{
                if(isDestroyed())return;
                System.arraycopy(formats,0,phoneVideo,0,3);syncOptions();
            });
        },"CheckVideoFormats").start();
        power.setOnClickListener(v->navigate(LAB,true));
        backToLab.setOnClickListener(v->navigate(LAB,false));
        startPower.setOnClickListener(v->{
            if(!PowerMeter.onBattery(this)){
                powerInfo.setText("手机正在外接供电，请拔掉充电线，等几秒再点。");return;
            }
            new android.app.AlertDialog.Builder(this)
            .setTitle("多帧与能耗对照")
            .setMessage("请保持亮度和取景稳定。手机交替测量持续取景与同一组画面的问答，比较三种压缩方式，不录音、不外放。红米 3 电流更新较慢，建议长测。")
            .setPositiveButton("长测约 10 分钟",(d,i)->submit("longPower"))
            .setNeutralButton("短测约 2 分钟",(d,i)->submit("power")).setNegativeButton("取消",null).show();
        });
        for(int i=0;i<tabs.length;i++){
            final int index=i;
            tabs[i].setOnClickListener(v->navigate(index,false));
        }
        pill.setOnClickListener(v->{
            if(active&&mode!=SETTINGS)showLink=!showLink;
            refresh();page.smoothScrollTo(0,0);
        });
        wait.setOnClickListener(v->{if(session==null)startListening();else close("已断开，可重新等待连接");});
        autoRun.setOnClickListener(v->queueDialog());
        bench.setOnClickListener(v->submit("test"));
        capture.setOnClickListener(v->toggleCamera());
        ask.setOnClickListener(v->submit("photo"));
        compression.setOnClickListener(v->submit("compression"));
        windows.setOnClickListener(v->submit("window"));
        transport.setOnClickListener(v->submit("transport"));
        pairedRun.setOnClickListener(v->{if(!online)submit("paired");});
        chatEntry.setOnClickListener(v->chooseEntry(false));
        taskEntry.setOnClickListener(v->chooseEntry(true));
        newThread.setOnClickListener(v->{
            if(busy)return;
            sendFresh=true;stopSpeech();answer.setText("下一次提问将开启新会话。");
            step.setVisibility(View.GONE);plan.setVisibility(View.GONE);refresh();
        });
        attach.setOnCheckedChangeListener((v,on)->{
            if(!on&&preview&&mode==VOICE)stopCamera();
            if(on&&mode==VOICE&&jarvis.isChecked()&&!taskMode)jarvis.setChecked(false);
            if(active&&mode==VOICE&&!busy)info.setText(on?"打开相机后按住说话，转向目标后稍作停留。":"仅发送语音，按住说话，松开发送。");
            layoutMode();refresh();
        });
        jarvis.setOnCheckedChangeListener((v,on)->{
            if(on)attach.setChecked(false);
            warmVoice(on);
            stopSpeech();refresh();
        });
        readSegments.setOnCheckedChangeListener((v,on)->{
            if(on)warmVoice(!taskMode&&jarvis.isChecked());
            if(!on){
                Mixed.Feed f=current;if(f!=null&&f.dialogue)f.mute();
                stopSpeech();
            }
            refresh();
        });
        hold.setOnTouchListener(this::talk);
        hold.setOnClickListener(v->{
            if(!busy)submit("voice");else releaseVoice(false);
        });
        cancel.setOnClickListener(v->{
            dismissQuestions();
            stop=true;stopSpeech();Mixed.Feed f=current;if(f!=null)f.cancel();
            focus.reset();cancel.setEnabled(false);
            if(task.equals("power"))powerInfo.setText("当前请求结束后停止。");
            else if(mode==LAB)labInfo.setText("正在停止…");else info.setText("正在取消…");
        });
        speak.setOnCheckedChangeListener((v,checked)->{
            readEnabled=checked;
            if(!checked)stopSpeech();
            voiceOptions();
        });
        checkVoice.setOnClickListener(v->{if(viaComputer())submit("checkVoice");else checkLocal();});
        rememberVoice(normalVoice,"normalVoice");
        rememberVoice(butlerVoice,"butlerVoice");
        rememberVoice(roleSpeed,"roleSpeed");
        checkRole.setOnClickListener(v->{
            if(!voiceControl||busy)return;
            new android.app.AlertDialog.Builder(this).setTitle("选择静音检测的声音")
                .setItems(new String[]{"问答与任务  ·  "+normalVoice.getSelectedItem(),
                        "贾维斯代配  ·  "+butlerVoice.getSelectedItem()},
                        (d,i)->{if(voiceControl&&!busy)submit(i==0?"checkRole":"checkButler");})
                .setNegativeButton("取消",null).show();
        });
        initVoice();voiceOptions();layoutMode();refresh();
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
    // 仅保存音色选项。联网确认、任务授权、取景和实际播放开关均不跨连接恢复。
    private void rememberVoice(Spinner spinner,String key){
        android.content.SharedPreferences prefs=getPreferences(MODE_PRIVATE);
        int index=prefs.getInt(key,0);
        spinner.setSelection(index>=0&&index<spinner.getCount()?index:0);
        spinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){
            public void onNothingSelected(AdapterView<?> view){}
            public void onItemSelected(AdapterView<?> view,View row,int position,long id){
                if(prefs.getInt(key,0)==position)return;
                prefs.edit().putInt(key,position).apply();
                roleResult.setVisibility(View.GONE);
                if(spinner!=roleSpeed)warmVoice(spinner==butlerVoice);
                voiceOptions();
                refresh();
            }
        });
    }
    private String selectedVoice(Spinner spinner){
        return voiceControl&&spinner.getSelectedItemPosition()>0?spinner.getSelectedItem().toString():"";
    }
    private String rolePreferences(){
        int index=roleSpeed.getSelectedItemPosition();
        return Link.voicePrefs(selectedVoice(normalVoice),selectedVoice(butlerVoice),index>0?70+index*5:0);
    }
    private void warmVoice(boolean butler){
        final Session owner=session;
        if(!active||owner==null||!roleTools||busy)return;
        final int generation=++warmGeneration;
        main.postDelayed(()->{
            if(session!=owner||generation!=warmGeneration||busy||!roleTools)return;
            Job warm=new Job("warm",null,"",null,0,0);
            warm.rolePrefs=rolePreferences();warm.warmButler=butler;
            owner.jobs.offer(warm);
        },400);
    }
    private String effectiveVoice(boolean butler){
        String selected=selectedVoice(butler?butlerVoice:normalVoice);
        return selected.isEmpty()?(butler?butlerRole:normalRole):selected;
    }
    private boolean viaComputer(){return voiceMode.getSelectedItemPosition()==1;}
    private void voiceOptions(){
        boolean remote=viaComputer(),usable=!remote||computerVoice;
        if(!usable&&speak.isChecked())speak.setChecked(false);
        speak.setEnabled(usable);
        checkVoice.setVisibility(View.VISIBLE);
        enable(checkVoice,usable&&!busy);
        String path=remote?(roleTools?"电脑角色 · "+effectiveVoice(false):naturalVoice?"电脑 MeloTTS · 蓝牙回传":"电脑系统音色 · 蓝牙回传"):
                ttsReady?"手机系统中文音色 · 无需回传音频":"手机内置音库 · 无需回传音频";
        voiceState.setText(usable?path+(readEnabled?" · 使用媒体音量":" · 朗读已关闭"):
                active?"电脑没有可用音色，可切换为手机离线。":"连接电脑后可用拟人朗读。");
    }
    private synchronized byte[] localPcm(String text)throws IOException{
        if(bank==null)bank=new OfflineVoice(getAssets().open("mandarin.bin"));
        return bank.render(text);
    }
    private void checkLocal(){
        stopSpeech();
        final int generation=speechGeneration;
        voiceState.setText("正在静音检测手机音色…");
        if(ttsReady&&tts!=null){
            try{
                File file=File.createTempFile("voice-check-",".wav",getCacheDir());
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener(){
                    public void onStart(String id){}
                    public void onError(String id){end(id,false);}
                    public void onDone(String id){end(id,true);}
                    private void end(String id,boolean ok){
                        if(!"check".equals(id))return;
                        boolean valid=ok&&file.length()>44;file.delete();
                        main.post(()->{if(generation==speechGeneration)voiceState.setText(valid?
                            "手机离线合成通过，未播放。":"系统音色合成失败。");});
                    }
                });
                if(tts.synthesizeToFile("手机离线语音已就绪。",new Bundle(),file,"check")==TextToSpeech.SUCCESS)return;
                file.delete();
            }catch(Exception ignored){}
            voiceState.setText("无法检测系统音色。");return;
        }
        new Thread(()->{
            boolean loaded=false;
            try{
                AudioTrack audio=loadAudio(localPcm("手机离线语音已就绪。"));
                if(audio!=null){audio.release();loaded=true;}
            }catch(Exception ignored){}
            final boolean passed=loaded;
            main.post(()->{if(generation==speechGeneration)voiceState.setText(passed?
                    "手机内置音库检测通过，已装载，未播放。":"手机音库检测失败，请切换到电脑拟人。");});
        },"CheckLocalVoice").start();
    }
    private void localAnswer(String text){
        if(!readEnabled||viaComputer())return;
        if(ttsReady&&tts!=null){
            try{
                if(tts.speak(text,TextToSpeech.QUEUE_FLUSH,null,"reply")==TextToSpeech.SUCCESS)return;
            }catch(RuntimeException ignored){}
        }
        final int generation=speechGeneration;
        new Thread(()->{
            byte[] pcm;
            try{pcm=localPcm(text);}catch(Exception e){pcm=new byte[0];}
            final int bytes=pcm.length;
            AudioTrack audio=loadAudio(pcm);
            main.post(()->{
                if(generation!=speechGeneration||!readEnabled||viaComputer()||isDestroyed()){
                    if(audio!=null)audio.release();return;
                }
                if(audio==null){voiceState.setText("本次未能使用内置音库，保留文字回答。");return;}
                playAnswer(audio,bytes);
            });
        },"OfflineReply").start();
    }
    private void stopSpeech(){
        speechGeneration++;
        SegmentPlayer old=stream;stream=null;if(old!=null)old.shutdown();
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
            voiceState.setText("正在朗读 · 关闭朗读开关可停止");
            main.postDelayed(()->{
                if(playing==track){stopSpeech();voiceOptions();}
            },bytes/32+500L);
        }catch(RuntimeException e){stopSpeech();voiceState.setText("播放失败，保留文字回答。");}
    }
    @Override protected void onResume(){super.onResume();if(session==null)listDevices();}
    @Override public void onWindowFocusChanged(boolean focused){
        super.onWindowFocusChanged(focused);
        if(!focused&&busy&&task.equals("queue")){
            stop=true;
            if(current!=null)current.cancel();
        }
    }
    @Override protected void onStop(){
        close("已退出前台");stopCamera();sent.setImageDrawable(null);sent.setVisibility(View.GONE);
        super.onStop();
    }
    @Override protected void onDestroy(){
        stopSpeech();if(tts!=null){tts.shutdown();tts=null;}super.onDestroy();
    }

    private void enable(View v,boolean enabled){v.setEnabled(enabled);v.setAlpha(enabled?1f:.49f);}
    private void chooseEntry(boolean tasks){
        if(busy||legacyVoice)return;
        if(taskMode!=tasks){
            taskMode=tasks;
            warmVoice(!tasks&&jarvis.isChecked());
            attach.setChecked(false);
            if(preview)stopCamera();
            stopSpeech();answer.setText("等待提问");step.setVisibility(View.GONE);plan.setVisibility(View.GONE);
            info.setText("按住说话，松开发送，上滑取消。");
        }
        layoutMode();refresh();
    }
    private int lastQuestion=PHOTO;
    private boolean showLink;
    private void navigate(int destination,boolean measurement){
        if(busy)return;
        question.clearFocus();
        android.view.inputmethod.InputMethodManager keyboard=(android.view.inputmethod.InputMethodManager)
                getSystemService(INPUT_METHOD_SERVICE);
        if(keyboard!=null)keyboard.hideSoftInputFromWindow(question.getWindowToken(),0);
        if(destination==PHOTO||destination==VOICE)lastQuestion=destination;
        if(preview&&(destination==SETTINGS||destination==LAB||powerDetail))stopCamera();
        stopSpeech();step.setVisibility(View.GONE);plan.setVisibility(View.GONE);
        if(destination==VOICE&&!legacyVoice&&!attach.isChecked()&&preview)stopCamera();
        mode=destination;
        powerDetail=destination==LAB&&measurement;
        showLink=false;
        if(powerDetail)powerInfo.setText("");
        if(mode==VOICE)info.setText(!active?"请先连接电脑。":(preview||dialogue&&!attach.isChecked())?"按住说话，松开发送，上滑取消。":"打开相机后按住说话，松开发送，上滑取消。");
        if(mode==PHOTO)info.setText(preview?"对准目标，等相机对焦后提问。":"打开相机，输入问题或选择常用问法。");
        layoutMode();refresh();page.scrollTo(0,0);
    }
    @Override public void onBackPressed(){
        if(!busy&&powerDetail){navigate(LAB,false);return;}
        if(!busy&&(mode==LAB||mode==SETTINGS)){navigate(lastQuestion,false);return;}
        super.onBackPressed();
    }
    private void cameraMessage(String message){
        (powerDetail?powerInfo:info).setText(message);
    }
    private String serviceName(){return service==1?"Codex":service==2?"API":"本地模型";}
    private boolean modelUsable(){return (availableModels&(1<<service))!=0;}
    private void refresh(){
        boolean ready=active&&!busy;
        boolean live=dialogue&&mode==VOICE;
        boolean tasks=live&&taskMode;
        for(Spinner option:new Spinner[]{normalVoice,butlerVoice,roleSpeed})
            enable(option,!busy&&(!active||voiceControl));
        roleNote.setText(!active?"可先选择音色，连接新版电脑后生效。":
                !dialogue?"请更新电脑端以使用角色朗读。":
                !segments?"电脑尚未安装角色语音，仍可使用文字回答。":
                !voiceControl?"请在电脑「语音与任务」中选择音色。":
                "在「语音交互」打开朗读。静音检测只合成固定短句，不会外放。");
        enable(checkRole,ready&&voiceControl);
        if(mode==VOICE&&!legacyVoice){
            enable(chatEntry,!busy);enable(taskEntry,!busy);
            enable(jarvis,ready);enable(attach,ready);enable(newThread,ready&&taskAllowed);
            enable(readSegments,segments&&(!busy||readSegments.isChecked()));
            String playback=segments?" · "+effectiveVoice(jarvis.isChecked()&&!tasks):" · 角色语音未安装";
            String notice=tasks?(taskAllowed?
                (sendFresh?"下一轮新建会话":"沿用本次连接的会话")+(taskWrite?" · 工作区可写":" · 只读")+(taskSearch?" · 联网搜索":""):
                "请在电脑「语音与任务」中启用 Codex 后重连"):
                (jarvis.isChecked()?"娱乐对话 · 不执行任务":"普通问答 · 可用“贾维斯”开头接梗");
            taskHint.setText(active?notice+playback:taskMode?"连接已启用任务的电脑后可用。":"连接电脑即可说话，默认不取景。");
        }
        online=active&&service!=0;
        modelMode.setEnabled(!busy&&(!active||chooseModel));
        String explanation=service==0?"画面和录音留在手机与电脑之间。":
                service==1?"使用电脑已登录的 Codex。确认后发送画面和问题文字，消耗账号额度。":
                "使用电脑配置的视觉 API。确认后发送画面和问题文字，可能计费。";
        if(active&&!chooseModel)explanation="此电脑版本只支持在电脑切换模型。";
        else if(active&&!modelUsable())explanation=service==2?
                "未配置 API。请断开连接，在电脑设置中填写地址、模型和密钥，再重新连接。":
                "电脑未检测到 Codex，请安装并登录后重新连接。";
        else if(service==2&&!apiName.isEmpty())explanation=apiName+"\n"+explanation;
        modelNote.setText(explanation);modelNote.setTextColor(active&&!modelUsable()?0xffb33a2a:MUTED);
        peers.setEnabled(session==null);
        pill.setText(active?"蓝牙已连接":session!=null?"等待中":"蓝牙未连接");
        pill.setTextColor(active?MINT:session!=null?BLUE:MUTED);
        pill.setBackground(surface(active?0xffd4f7ed:session!=null?SOFT:0xffe2e9f4,20));
        boolean expanded=!active||showLink||mode==SETTINGS;
        dock.setVisibility(expanded?View.VISIBLE:View.GONE);
        pill.setContentDescription(pill.getText()+(expanded?"，查看连接信息":"，展开连接信息"));
        wait.setText(session!=null?"断开":mayConnect()?"等待电脑连接":"授权蓝牙");
        paint(wait,session==null?BLUE:SOFT,session==null?WHITE:BLUE,11);
        for(Button tab:tabs)tab.setEnabled(!busy);
        answerType.setText(!active?"模型回答":online?serviceName()+" 在线回答":"本地回答");
        if(tasks)answerType.setText("Codex 任务");
        else if(live&&jarvis.isChecked())answerType.setText("贾维斯"+(segments?" · "+effectiveVoice(true):""));
        route.setVisibility(mode==SETTINGS||online||tasks?View.VISIBLE:View.GONE);
        route.setText(mode==SETTINGS||!online?"手机通过蓝牙连接电脑  ·  离开前台将断开":
                modelUsable()?"画面和问题发给 "+serviceName()+" · 语音本机识别":serviceName()+" 未配置 · 请查看设置");

        if(tasks)route.setText("电脑本地转写 · 任务发给 Codex · 审批在电脑完成");
        else if(live&&online)route.setText("问题文字"+(attach.isChecked()?"和画面":"")+"将发给 "+serviceName());
        enable(bench,ready);enable(transport,ready);enable(pairedRun,ready&&!online);
        enable(autoRun,ready);
        autoRun.setText(queueLabel.isEmpty()?"无人值守实验":queueLabel);
        enable(compression,ready&&compressionReady);enable(windows,ready&&compressionReady);
        enable(power,!busy&&!online&&(!active||seriesReady));
        enable(backToLab,!busy);enable(startPower,ready&&preview&&seriesReady&&!online);
        if(powerDetail){
            String setup=edge.getSelectedItem()+" · "+frames.getSelectedItem()+" · "+interval.getSelectedItem();
            powerHint.setText(!active?"请连接电脑，使用本地模型。":
                    online?"请在电脑切换到本地模型，再重新连接。":
                    !seriesReady?"请更新电脑端以支持多帧测量。":
                    busy?setup+"  ·  保持亮度和取景稳定，请勿接电。":
                    setup+"  ·  打开相机并拔掉充电线。三种压缩方式会轮流测试，全程静音。");
        }
        powerInfo.setVisibility(powerDetail?View.VISIBLE:View.GONE);
        progress.setVisibility((busy&&mode==LAB&&!powerDetail)||progress.getProgress()>0?View.VISIBLE:View.GONE);
        if(!busy){
            hold.setText("按住说话");paint(hold,BLUE,WHITE,12);
            if(active&&progress.getProgress()==0)labInfo.setText(online?"在线模式不能运行能耗测量和配对回放。":
                    !seriesReady?"多帧测量需要更新电脑端。":"配对回放前请在电脑预热本地模型。");
        }
        boolean series=!busy&&(!active||seriesReady);
        boolean differential=!busy&&(!active||compressionReady&&(!online||seriesReady));
        for(View v:new View[]{frames,edge,interval,improve,enhance})enable(v,series);
        enable(compress,differential);enable(codec,differential);
        availability.setVisibility(active&&frameLimit<10?View.VISIBLE:View.GONE);
        availability.setText(seriesReady?"电脑端仅支持 2 至 4 帧，请更新电脑端。":"电脑端只支持单帧，本次连接使用 640 px 原图。");
        enable(ask,ready&&preview);enable(checkVoice,!busy&&(!viaComputer()||computerVoice));
        voiceMode.setEnabled(!busy);
        enable(hold,active&&(preview||live&&!attach.isChecked())&&(!tasks||taskAllowed)&&(!busy||task.equals("voice")));
        cancel.setVisibility(busy&&!task.equals("photo")&&!task.startsWith("check")?View.VISIBLE:View.GONE);
        cancel.setEnabled(!stop);question.setEnabled(!busy);presets.setEnabled(!busy);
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
            if(!showingCamera())return;
            if(has(Manifest.permission.CAMERA))toggleCamera();
            else cameraMessage("未授权相机，仍可进行传输检测。");
        }
    }
    private void updateCamera(){
        if(camera!=null)camera.configure(seriesReady?320*(1+edge.getSelectedItemPosition()):640,
             seriesReady?250<<Math.max(0,interval.getSelectedItemPosition()):500,seriesReady?frameCount():3);
    }
    private void toggleCamera(){
        if(preview){stopCamera();cameraMessage("相机已关闭。");return;}
        if(!has(Manifest.permission.CAMERA)){
            requestPermissions(new String[]{Manifest.permission.CAMERA},12);return;
        }
        cameraMessage(powerDetail?"保持取景稳定，稍等片刻再开始测量。":
                mode==VOICE?"按住说话，松开发送，上滑取消。":"对准目标，稍等相机对焦后提问。");
        preview=true;view.setVisibility(View.VISIBLE);camera.start();refresh();
    }
    private void stopCamera(){
        if(session!=null)session.reference=null;
        preview=false;camera.stop();sent.setVisibility(View.GONE);view.setVisibility(View.GONE);refresh();
    }
    private void close(String message){
        dismissQuestions();
        Session prev=session;session=null;
        boolean currentTaskInFlight=current!=null&&current.entry.equals("task")&&current.release>=0;
        stop=true;if(current!=null)current.cancel();current=null;focus.reset();
        if(powerDetail)powerInfo.setText(busy?"已断开，测量停止。":"请重新连接电脑。");
        boolean uncertain=busy&&currentTaskInFlight;
        if(uncertain){
            answer.setText("任务连接中断，结果未知。文件可能已经写入，请到电脑核对后再决定是否重试。");
            message="Codex 任务结果未知，未自动重发。";
        }
        if(busy&&(mode==PHOTO||mode==VOICE))info.setText(uncertain?"未自动重发，重连后将新建会话。":"传输已停止，请重新连接。");
        if(prev!=null){prev.reference=null;prev.shutdown();}
        dialogue=legacyVoice=taskMode=taskAllowed=taskConfirmed=segments=sendFresh=voiceControl=roleTools=phoneInput=false;
        roleResult.setVisibility(View.GONE);
        if(preview&&mode==VOICE)stopCamera();
        attach.setChecked(false);jarvis.setChecked(false);readSegments.setChecked(false);layoutMode();step.setVisibility(View.GONE);plan.setVisibility(View.GONE);
        seriesReady=onlineConsent=compressionReady=showLink=false;camera.reset();updateCamera();
        active=busy=false;online=false;progress.setProgress(0);labInfo.setText("连接电脑后选择实验。");
        computerVoice=naturalVoice=chooseModel=false;frameLimit=10;peerVideo=3;
        availableModels=1;apiName="";
        speak.setChecked(false);stopSpeech();voiceOptions();syncOptions();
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
        String rolePrefs,photoPrefs;
        boolean warmButler;
        int method,number,gap,adjust,trial,route=-1;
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
        else{f.release();showSending(f);}
        paint(hold,SOFT,BLUE,12);focus.reset();
    }
    private void showSending(Mixed.Feed f){
        if(current!=f||f.cancelled)return;
        hold.setText("正在识别…");paint(hold,SOFT,BLUE,12);focus.reset();
        info.setText(f.dialogue&&f.picture?"正在整理说话期间的画面…":"录音结束，等待电脑回答。");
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
            if(job.method>=FrameSeries.AVC){
                byte[][] units=VideoEncoder.encode(job.shots,job.method);
                return FrameSeries.pack(h,times,job.press,job.gap,job.method,job.adjust,job.trial,units);
            }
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
    private void queueDialog(){
        if(!queueReady||online||taskAllowed||!compressionReady||!seriesReady){
            labInfo.setText("请使用新版工作台，选择本地模型并关闭 Codex 任务后重连。");
            return;
        }
        final Session owner=session;
        LinearLayout panel=new LinearLayout(this);
        int space=(int)(getResources().getDisplayMetrics().density*20);
        panel.setOrientation(LinearLayout.VERTICAL);panel.setPadding(space,space/2,space,0);
        Spinner plan=new Spinner(this);
        String[] names={"短版 · 16 套 · 696 条 · 预留 20 分钟","标准版 · 40 套 · 1740 条 · 预留 50 分钟",
            "含问答版 · 41 套 · 1840 条 · 预留 60 分钟","仅跑下方扩展"};
        plan.setAdapter(new ArrayAdapter<String>(this,android.R.layout.simple_spinner_dropdown_item,names));
        plan.setSelection(1);panel.addView(plan);
        CheckBox voice=new CheckBox(this),role=new CheckBox(this);
        voice.setText("加测语音取景 · 54 轮本地问答");role.setText("加测角色静音装载 · 预热及 10 次");
        panel.addView(voice);panel.addView(role);
        EditText minutes=new EditText(this);
        minutes.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        minutes.setHint("时间预算（分钟，留空不限）");panel.addView(minutes);
        TextView note=new TextView(this);
        note.setText("只用内置素材。无需说话、开相机或外放。扩展另计时。保持前台，离开页面会停止。结果存在电脑 D 盘 NearView-实验。");
        panel.addView(note);
        ScrollView body=new ScrollView(this);body.addView(panel);
        new android.app.AlertDialog.Builder(this).setTitle("无人值守实验").setView(body)
            .setNegativeButton("返回",null).setPositiveButton("开始实验",(d,k)->{
                try{
                    String limit=minutes.getText().toString();
                    int value=limit.isEmpty()?0:Integer.parseInt(limit);
                    if(value<0||value>1440)throw new IllegalArgumentException();
                    int index=plan.getSelectedItemPosition();
                    if(index==3&&!voice.isChecked()&&!role.isChecked()){
                        labInfo.setText("请至少选择一项扩展。");return;
                    }
                    queueSetup=new JSONObject().put("op","start").put("tier",new String[]{"short","standard","full","extra"}[index])
                        .put("minutes",value).put("voice",voice.isChecked()).put("role",role.isChecked()).toString();
                    main.post(()->{if(session==owner&&mode==LAB&&!busy)submit("queue");});
                }catch(Exception e){labInfo.setText("请输入 1 至 1440 分钟或留空。");}
            }).show();
    }
    private void submit(String action){
        boolean extended=action.equals("longPower");
        String kind=extended?"power":action;
        Session s=session;
        if(!active||busy||s==null)return;
        boolean measure=kind.equals("power");
        boolean voice=kind.equals("voice"),photo=kind.equals("photo")||measure;
        if(measure&&(!powerDetail||!preview||online||!seriesReady))return;
        boolean live=voice&&dialogue, tasks=live&&taskMode, picture=photo||(voice&&(!live||attach.isChecked()));
        boolean roleTest=kind.equals("checkRole")||kind.equals("checkButler");
        if(roleTest&&!voiceControl)return;
        if(tasks&&!taskAllowed){info.setText("请在工作台启用任务后重连");return;}
        if(tasks&&!taskConfirmed){
            new android.app.AlertDialog.Builder(this).setTitle("确认使用 Codex 任务")
                .setMessage("录音在电脑转写。本次连接的任务文字及主动勾选的画面会发给 Codex，消耗已登录账号的额度。当前工作目录"
                    +(taskWrite?"可写":"只读")+(taskSearch?"，可联网搜索。":"，已关闭网页搜索。")
                    +"需要审批时请在电脑确认。停止不会撤销已经执行的操作。确认后请重新按住说话。")
                .setPositiveButton("同意本次连接",(d,i)->{if(session==s&&taskMode)taskConfirmed=true;})
                .setNegativeButton("取消",null).show();return;
        }
        if(!live&&(photo||voice)&&seriesReady&&frameCount()>frameLimit){
            cameraMessage("电脑端需要更新，或在设置中选择 2 至 4 帧。");return;
        }
        if(!live&&!measure&&(photo||voice)&&videoUnavailable()){
            cameraMessage("所选视频编码不可用，请在设置中更换分辨率或压缩方式。");return;
        }
        if(measure&&!PowerMeter.onBattery(this)){powerInfo.setText("请先拔掉充电线。");return;}
        if(!tasks&&(voice||photo)&&!modelUsable()){cameraMessage(modelNote.getText().toString());return;}
        if(!tasks&&(voice||photo)&&online&&!onlineConsent){
            int target=service;
            String name=serviceName()+(target==2?"（"+apiName+"）":"");
            new android.app.AlertDialog.Builder(this).setTitle("确认使用 "+serviceName())
                .setMessage("本次连接的画面与问题文字将发给 "+name+"，可能消耗额度。录音留在电脑本地识别。确认后请重新提问。切换服务或断开后需重新确认。")
                .setPositiveButton("同意本次使用",(d,i)->{if(session==s&&service==target)onlineConsent=true;})
                .setNegativeButton("取消",null).show();
            return;
        }
        if(voice&&!has(Manifest.permission.RECORD_AUDIO)){
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},13);return;
        }
        String prompt=question.getText().toString().trim();
        Bitmap image=picture&&!live?camera.latest():null;
        if(picture&&!live&&(image==null||Mixed.now()-camera.frameAt>1200000)){
            cameraMessage("等待清晰的实时取景画面，请稍后再试。");return;
        }
        if(photo&&prompt.isEmpty()){cameraMessage("请输入问题或选择常用问法。");return;}
        long press=Mixed.now();
        List<FrameSeries.Shot<Bitmap>> shots=null;
        if(!live&&seriesReady&&(photo||voice)){
            int count=frameCount();
            shots=camera.ring.select(count,camera.gap,press);
            if(shots.size()!=count){
                String text="正在缓冲，请保持取景 "+((count*camera.gap+999)/1000)+" 秒后重试。";
                cameraMessage(text);return;
            }
        }
        stopSpeech();voiceOptions();
        stop=false;task=kind;busy=true;
        final Mixed.Feed f=voice?new Mixed.Feed():null;
        current=f;
        Job job=new Job(kind,image,kind.equals("queue")?queueSetup:prompt,f,policy.getSelectedItemPosition(),window.getSelectedItemPosition());
        if(roleTools&&(photo||kind.equals("checkVoice")))job.photoPrefs=rolePreferences();
        if(chooseModel)job.route=tasks?1:(photo||voice)?service:0;
        if(live){
            f.dialogue=true;f.picture=picture;
            f.phoneInput=tasks&&phoneInput;
            f.entry=tasks?"task":jarvis.isChecked()?"jarvis":"chat";
            f.read=readSegments.isChecked()&&segments;f.fresh=tasks&&sendFresh;
            if(voiceControl)f.voicePrefs=rolePreferences();
            if(f.read){
                SegmentPlayer player=new SegmentPlayer(()->s.post(()->{
                    if(current==f||current==null)info.setText("播放器不可用，已保留文字");
                }));
                stream=player;player.start();
            }
        }
        step.setVisibility(View.GONE);plan.setVisibility(View.GONE);
        if(roleTest){
            job.rolePrefs=rolePreferences();
            roleResult.setText("正在检测角色合成与手机装载，首次加载可能需要一两分钟。");
            roleResult.setVisibility(View.VISIBLE);
            refresh();s.jobs.offer(job);return;
        }
        if(kind.equals("checkVoice")){
            voiceState.setText("正在检测蓝牙回传和音频装载，不会播放。");
            refresh();s.jobs.offer(job);return;
        }
        if(photo||voice){
            job.longPower=extended;
            job.read=readEnabled&&!measure;
            job.shots=shots;job.press=press;job.gap=camera.gap;
            job.adjust=seriesReady?selectedAdjustment():0;
            if(measure)powerInfo.setText("准备测试，保持取景和亮度不变。");
            job.viaComputer=viaComputer()&&computerVoice;
            job.method=compressionReady&&(!online||seriesReady)?selectedMethod():FrameEncoder.JPEG;
            job.number=++s.sequence;
            if(s.reference!=null&&s.reference.fresh())job.reference=s.reference;
            s.reference=null;
            sent.setVisibility(View.GONE);
            if(!measure){answer.setText("…");info.setText("正在发送画面…");}
        }else{
            progress.setMax(kind.equals("compression")?CompressionTrial.COUNT:kind.equals("test")||kind.equals("window")?20:kind.equals("paired")?100:80);
            progress.setProgress(0);labInfo.setText("正在准备测试素材…");
        }
        if(voice){
            f.live=true;
            if(picture){
                f.frameAt=camera.frameAt;
                f.width=live?camera.edge*3/4:image.getWidth();f.height=live?camera.edge:image.getHeight();
            }
            focus.recording=true;focus.invalidate();
            hold.setText("松开发送  ·  上滑取消");paint(hold,MINT,WHITE,12);
            info.setText("采集中，最长 15 秒。");
            new Recorder(f,(level,frames)->s.post(()->{
                if(current!=f||f.release>=0)return;
                focus.add(level);
                hold.setText(String.format(Locale.CHINA,"松开发送   %.1f 秒   上滑取消",frames/50.0));
            }),()->s.post(()->showSending(f))).start();
            if(live){
                if(picture)camera.begin(f);
            }else new Thread(()->{
                try{
                    byte[] jpeg=prepare(job);f.image(jpeg);
                    s.post(()->{if(current==f&&!f.cancelled)showThumb(job);});
                }catch(Exception ex){f.fail(ex instanceof IOException?ex.getMessage():"画面压缩失败");}
            },"EncodePreview").start();
            main.postDelayed(()->{if(f==current){releaseVoice(false);focus.reset();}},15000);
        }
        refresh();s.jobs.offer(job);
    }
    private void showThumb(Job job){
        sent.setImageBitmap(job.image);sent.setVisibility(View.VISIBLE);
        sent.setContentDescription("本次取景原图，重建效果见电脑端");
    }
    private final class Session extends Thread {
        final BluetoothDevice allowed;
        int sequence;
        FrameEncoder.Reference reference;
        private String confirm(Job job){
            if(job.shots!=null){
                String method=job.method==FrameSeries.AVC?"H.264":job.method==FrameSeries.HEVC?"H.265":FrameEncoder.METHODS[job.method];
                return job.shots.size()+" 帧 · "+job.image.getHeight()+"px · "+method+"   ";
            }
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
                arm(46000);
                String routeInfo=link.hello(new JSONObject().put("model",Build.MODEL).put("android",Build.VERSION.RELEASE)
                        .put("sdk",Build.VERSION.SDK_INT).put("frameCodec",1).put("tts",ttsReady).put("replyAudio",1)
                        .put("voiceChoice",1).put("dialogue",1).put("voiceControl",1).put("routeChoice",1).put("series",1).put("maxFrames",10).put("video",phoneFormats)
                        .put("codex",1).put("roleTools",1).put("phoneInput",1).put("queue",1).put("app","0.9.3").toString());
                JSONObject policy=routeInfo.isEmpty()?new JSONObject():new JSONObject(routeInfo);
                if(policy.optBoolean("api",false))throw new IOException("请在电脑端使用本地模型或升级至 Codex 版本");
                final boolean api=policy.optInt("codex",0)==1;
                final boolean series=policy.optInt("series",0)==1;
                if(series)link.synchronize();
                long ping=link.ping();main.removeCallbacks(timeout);
                post(()->{
                    frameLimit=policy.optInt("maxFrames",4)==10?10:4;
                    peerVideo=series&&policy.optInt("frameCodec",0)==1?policy.optInt("video",0)&3:0;
                    seriesReady=series;camera.reset();updateCamera();syncOptions();
                    compressionReady=policy.optInt("frameCodec",0)==1;
                    queueReady=policy.optInt("queue",0)==1;
                    if(!series)compress.setChecked(false);
                    chooseModel=policy.has("routes");
                    dialogue=policy.optInt("dialogue",0)==1&&chooseModel;
                    legacyVoice=!dialogue;
                    if(legacyVoice)taskMode=false;
                    taskAllowed=dialogue&&policy.optInt("tasks",0)==1;
                    segments=dialogue&&policy.optInt("segments",0)==1;
                    voiceControl=segments&&policy.optInt("voiceControl",0)==1;
                    roleTools=voiceControl&&policy.optInt("roleTools",0)==1;
                    phoneInput=taskAllowed&&policy.optInt("phoneInput",0)==1;
                    normalRole=policy.optString("character","");butlerRole=policy.optString("butler","");
                    taskWrite=policy.optBoolean("taskWrite",false);taskSearch=policy.optBoolean("taskSearch",false);
                    if(dialogue&&mode==VOICE&&!attach.isChecked()&&preview)stopCamera();
                    if(dialogue&&mode==VOICE)info.setText("按住说话，松开发送，上滑取消。");
                    if(legacyVoice&&mode==VOICE)info.setText("旧版工作台，请打开相机后按住说话。");
                    layoutMode();
                    availableModels=policy.optInt("routes",api?2:1);
                    if(!chooseModel||!manualModel)service=policy.optInt("defaultRoute",api?1:0);
                    if(service<0||service>2)service=0;
                    modelMode.setSelection(service);
                    apiName=policy.optString("apiName","");
                    online=service!=0;active=true;
                    computerVoice=policy.optInt("replyAudio",0)==1;
                    naturalVoice=policy.optInt("naturalVoice",0)==1;
                    voiceOptions();
                    if(roleTools&&!selectedVoice(normalVoice).isEmpty())warmVoice(false);
                    status.setText(String.format(Locale.CHINA,"蓝牙往返 %.1f ms",ping/1000.0)+(series?(link.aligned?String.format(Locale.CHINA," · 对时 ±%.1f ms",link.clockRadius):" · 对时待复核"):""));
                    refresh();
                });
                while(session==this){
                    Job job=jobs.poll(12,TimeUnit.SECONDS);
                    if(session!=this)break;
                    if(series && System.nanoTime()-link.syncedAt>50000000000L){
                        arm(30000);link.synchronize();main.removeCallbacks(timeout);
                    }
                    if(job==null){arm(18000);link.ping();main.removeCallbacks(timeout);continue;}
                    if(job.kind.equals("warm")){
                        arm(18000);link.warmRole(job.warmButler,job.rolePrefs);main.removeCallbacks(timeout);
                        continue;
                    }
                    link.route=job.route;
                    if(job.kind.equals("queue"))runQueue(link,job);
                    else if(job.rolePrefs!=null)checkRoleSound(link,job);
                    else if(job.kind.equals("checkVoice"))receiveSpeech(link,true,job.photoPrefs);
                    else if(job.kind.equals("power"))runPower(link,job);
                    else if(job.kind.equals("test"))runTest(link);
                    else if(job.kind.equals("photo"))runPhoto(link,job);
                    else if(job.kind.equals("voice"))runVoice(link,job);
                    else if(job.kind.equals("compression"))runCompression(link);
                    else runPlan(link,job.kind);
                    main.removeCallbacks(timeout);
                    post(()->{dismissQuestions();busy=false;current=null;focus.reset();refresh();});
                }
            }catch(Exception e){
                String why=e.getMessage();
                post(()->close("连接结束，请重新等待。"+(why==null?"":why)));
            }finally{main.removeCallbacks(timeout);shutdown();}
        }

        private String assetDigest()throws Exception{
            String[] files=getAssets().list("");
            Arrays.sort(files);
            StringBuilder s=new StringBuilder();
            for(String file:files){
                if(!file.matches("q[0-9]{2}\\.(jpg|pcm)|size(40|120)\\.jpg|voice[13]\\.pcm|(paired|transport)\\.txt|mandarin\\.bin"))continue;
                java.security.MessageDigest hash=java.security.MessageDigest.getInstance("SHA-256");
                try(InputStream in=getAssets().open(file)){
                    byte[] buf=new byte[8192];int length;
                    while((length=in.read(buf))!=-1)hash.update(buf,0,length);
                }
                s.append(file).append(':');
                for(byte b:hash.digest())s.append(String.format(Locale.US,"%02x",b&255));
                s.append('\n');
            }
            return Link.digest(s.toString().getBytes("UTF-8"));
        }
        private VoiceReplay replay(JSONObject plan)throws Exception{
            String audio=plan.getString("pcm");
            if(!audio.matches("q[0-9]{2}\\.pcm"))throw new IOException("录音名无效");
            String files=plan.getString("photos");
            String[] names=files.isEmpty()?new String[0]:files.split("\\|");
            if(names.length!=0&&names.length!=6)throw new IOException("候选图数量无效");
            byte[][] photos=new byte[names.length][];int[][] colors=new int[names.length][];
            for(int n=0;n<names.length;n++){
                if(!names[n].matches("q[0-9]{2}\\.jpg"))throw new IOException("候选图名无效");
                photos[n]=Mixed.load(getAssets().open(names[n]));
                Bitmap full=BitmapFactory.decodeByteArray(photos[n],0,photos[n].length);
                Bitmap small=Bitmap.createScaledBitmap(full,VoiceFrames.W,VoiceFrames.H,true);
                colors[n]=new int[VoiceFrames.W*VoiceFrames.H];
                small.getPixels(colors[n],0,VoiceFrames.W,0,0,VoiceFrames.W,VoiceFrames.H);
                small.recycle();full.recycle();
            }
            return new VoiceReplay(Mixed.load(getAssets().open(audio)),photos,colors);
        }
        private void runQueue(Link link,Job job)throws Exception{
            arm(180000);
            android.content.Intent battery=registerReceiver(null,new android.content.IntentFilter(android.content.Intent.ACTION_BATTERY_CHANGED));
            JSONObject message=new JSONObject(job.prompt).put("assets",assetDigest())
                .put("power",battery==null?-1:battery.getIntExtra("plugged",-1))
                .put("level",battery==null?-1:battery.getIntExtra("level",-1));
            Set<String> seen=new HashSet<>();
            link.route=0;
            while(session==this){
                arm(180000);
                JSONObject plan=new JSONObject(link.queue(message.put("cancel",stop).toString()));
                if(plan.has("finish")){
                    String text=plan.getString("finish");
                    queueLabel="";
                    post(()->{progress.setProgress(0);labInfo.setText(text);});
                    // refresh 在空闲时会恢复默认提示，完成后再显示本轮结果。
                    post(()->main.post(()->{if(session==this&&!busy)labInfo.setText(text);}));
                    return;
                }
                String id=plan.getString("id"),action=plan.getString("action");
                if(!seen.add(id)||seen.size()>106)throw new IOException("实验编号重复");
                message=new JSONObject().put("op","next").put("id",id);
                if(stop)continue;
                if(System.nanoTime()-link.syncedAt>50000000000L)link.synchronize();
                if(stop||session!=this)continue;
                int count=plan.getInt("count");
                queueLabel=plan.getString("label");
                post(()->{autoRun.setText(queueLabel);progress.setMax(count);progress.setProgress(0);labInfo.setText(id+"  正在运行");});
                if(action.equals("test"))runTest(link);
                else if(action.equals("compression"))runCompression(link);
                else if(action.equals("window")||action.equals("transport")||action.equals("paired"))runPlan(link,action);
                else if(action.equals("checkRole")){
                    job.rolePrefs=Link.voicePrefs("","",100);
                    checkRoleSound(link,job);
                }else if(action.equals("voice")){
                    VoiceReplay run=replay(plan);
                    Mixed.Feed f=new Mixed.Feed();current=f;
                    if(!stop){
                        run.run(link,f);
                        message.put("targets",new org.json.JSONArray(run.targets)).put("actual",new org.json.JSONArray(run.actual))
                            .put("selected",new org.json.JSONArray(run.selected)).put("origin",run.origin).put("release",run.release);
                    }
                }else throw new IOException("未知实验动作");
                current=null;
            }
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
        private void readAnswer(Link link,Job job,String text)throws IOException{
            if(!job.read||!readEnabled||stop||session!=this)return;
            if(!job.viaComputer){post(()->{if(!stop)localAnswer(text);});return;}
            post(()->{if(readEnabled)voiceState.setText("正在接收电脑合成的语音…");});
            receiveSpeech(link,false,job.photoPrefs);
        }
        private void checkRoleSound(Link link,Job job)throws IOException{
            arm(180000);
            boolean butler=job.kind.equals("checkButler");
            long start=Mixed.now();
            byte[] pcm=link.roleCheck(butler,job.rolePrefs);
            AudioTrack track=loadAudio(pcm);
            long elapsed=(Mixed.now()-start)/1000;
            boolean loaded=track!=null;
            if(loaded)track.release();
            link.confirmSpeech(true,loaded);
            post(()->{
                roleResult.setText((butler?"贾维斯代配":"问答与任务")+(loaded?
                    String.format(Locale.CHINA," · 检测通过，已装载 %.1f 秒音频，用时 %d ms，未播放。",pcm.length/32000.0,elapsed):
                    " · 检测未通过，请检查电脑配音服务和媒体设备。"));
                roleResult.setVisibility(View.VISIBLE);
            });
        }
        private void receiveSpeech(Link link,boolean check,String preferences)throws IOException{
            arm(preferences==null?45000:180000);
            long start=Mixed.now();
            byte[] pcm=preferences==null?link.speech(check):check?link.roleCheck(false,preferences):link.photoSpeech(preferences);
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
            byte[] bytes;
            try{bytes=prepare(job);}
            catch(IOException ex){post(()->{answer.setText("未发送");info.setText(ex.getMessage());});return;}
            long encodingUs=Mixed.now()-encoding;
            post(()->{showThumb(job);info.setText("正在等待模型回答…");});
            String[] finalText={""};
            Link.Times t=link.transfer(bytes,0,job.prompt,text->{
                finalText[0]=text;post(()->answer.setText(text));
            },encodingUs,job.press);
            String msg=String.format(Locale.CHINA,"%.1f KiB    收齐 %.0f ms    首字 %.0f ms",bytes.length/1024.0,t.ready/1000.0,t.first/1000.0);
            post(()->info.setText(confirm(job)+msg));
            readAnswer(link,job,finalText[0]);
        }
        private void runVoice(Link link,Job job)throws Exception{
            Mixed.Feed f=job.feed;arm(f.dialogue?1490000:185000);
            final SegmentPlayer player=stream;
            Mixed.Times t=new Mixed(link,f,new Mixed.Listen(){
                private volatile int silentPrompt;
                public void text(String value){post(()->{if(current==f&&!f.cancelled)answer.setText(value);});}
                public void profile(String voice,String butler){post(()->{
                    if(current==f&&!f.cancelled){
                        if(selectedVoice(normalVoice).isEmpty())normalRole=voice;
                        if(selectedVoice(butlerVoice).isEmpty())butlerRole=butler;
                        info.setText(f.picture?"已收到 "+f.shots+" 帧和语音。":"语音已收到，未发送画面。");
                        hold.setText(f.entry.equals("task")?"正在处理任务…":"正在回答…");
                        refresh();
                    }
                });}
                public void plan(String value){post(()->{if(current==f&&!f.cancelled){
                    plan.setText(value);plan.setVisibility(View.VISIBLE);
                }});}
                public void alert(String value){
                    if(player!=null)player.clearProgress();
                    status(value);
                }
                public void form(int token,String json){post(()->{
                    if(current!=f||!f.active(token)||isFinishing())return;
                    dismissQuestions();
                    try{
                        questions=new TaskQuestions(MainActivity.this,f,token,json,()->{
                            // 开始口述时，拦住尚在合成或传输中的追问，避免麦克风录到自己。
                            silentPrompt=token;
                            if(player!=null)player.clearProgress();
                        });
                    }catch(org.json.JSONException malformed){info.setText("请在电脑上回答追问");}
                });}
                public void draft(int token,int index,String text){post(()->{
                    if(current==f&&questions!=null&&questions.token==token)questions.draft(index,text);
                });}
                public void closeForm(int token){
                    if(silentPrompt==token)silentPrompt=0;
                    if(player!=null)player.clearProgress();
                    post(()->{
                        if(current==f&&questions!=null&&questions.token==token){
                            dismissQuestions();step.setText("追问已结束，等待任务继续…");
                        }
                    });
                }
                public void status(String value){post(()->{if(current==f&&!f.cancelled){
                    step.setText(value);step.setVisibility(View.VISIBLE);
                }});}
                public void audio(boolean progress,byte[] data){
                    if(progress&&f.active(silentPrompt))return;
                    if(player!=null&&!f.muted&&!f.cancelled&&player==stream)player.offer(progress,data);
                }
                public void firstAnswer(){
                    if(player!=null)player.prioritize();
                    post(()->{if(current==f&&!f.cancelled){step.setVisibility(View.GONE);plan.setVisibility(View.GONE);}});
                }
                public void finishedText(){post(()->{if(current==f&&!f.cancelled){
                    info.setText("正文已收齐");
                    hold.setText(f.read&&!f.muted?"正在接收角色语音…":"正在结束本轮…");
                }});}
                public void progress(int a,int b){}
            }).run("voice",job.policy,"live",0,0,0,job.window);
            if(player!=null){if(f.cancelled||!t.failure.isEmpty())player.shutdown();else player.end();}
            post(()->{
                if(!t.failure.isEmpty()){
                    step.setVisibility(View.GONE);plan.setVisibility(View.GONE);answer.setText(t.response.isEmpty()?t.failure:t.response+"\n\n"+t.failure);
                    info.setText(f.entry.equals("task")?"请先核对操作结果。若会话中断，点新建会话。":"可以再按住说话。");return;
                }
                if(f.fresh)sendFresh=false;
                String detail=f.dialogue?(f.picture?f.shots+" 帧 · ":"纯语音 · "):confirm(job);
                info.setText(detail+String.format(Locale.CHINA,"%s    语音 %.1f 秒    松手至首字 %.0f ms",job.policy,t.frames/50.0,t.first/1000.0));
            });
            if(!f.dialogue&&t.failure.isEmpty()&&!f.cancelled)readAnswer(link,job,t.response);
        }
        private void runPower(Link link,Job job)throws Exception{
            PowerMeter meter=new PowerMeter(MainActivity.this);
            long run=Mixed.now();
            int seconds=job.longPower?100:15;
            post(()->{showThumb(job);powerInfo.setText("固定同一组画面，正在预热…");});
            arm(185000);
            job.trial=2;job.method=0;
            link.transfer(prepare(job),0,job.prompt,null);
            job.trial=1;
            for(int part=0;part<6&&!stop;part++){
                int pair=part/2+1;
                boolean load=(part%2==1)^(pair==2);
                final String msg="第 "+(part+1)+" / 6 段 · "+(load?"多帧问答":"持续取景")+" · "+seconds+" 秒";
                post(()->powerInfo.setText(msg));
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
                                Link.Times t=link.transfer(bytes,0,job.prompt,null,Mixed.now()-started,started);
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
                powerInfo.setText(message);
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
