package campus.companion;

import android.app.AlertDialog;
import android.text.InputFilter;
import android.view.MotionEvent;
import android.view.View;
import android.widget.*;
import org.json.*;
import java.util.ArrayList;

/** 当前任务中途的非敏感追问。录音只生成草稿，提交必须再点一次。 */
final class TaskQuestions {
    final int token;
    private final MobileLayout screen;
    private final Mixed.Feed task;
    private final Runnable stopPrompt;
    private final AlertDialog dialog;
    private final TextView hint;
    private final ArrayList<EditText> edits=new ArrayList<>();
    private Mixed.Feed recording;
    private int waiting=-1;
    private boolean sending;

    TaskQuestions(MobileLayout screen,Mixed.Feed task,int token,String json,Runnable stopPrompt)throws JSONException{
        this.screen=screen;this.task=task;this.token=token;this.stopPrompt=stopPrompt;
        ScrollView scroll=new ScrollView(screen);
        LinearLayout sheet=new LinearLayout(screen);
        sheet.setOrientation(LinearLayout.VERTICAL);
        int gap=screen.dp(20);
        sheet.setPadding(gap,0,gap,gap);scroll.addView(sheet);
        hint=screen.label(sheet,"可选、可输入或按住口述。确认后才会提交给 Codex。",14,MobileLayout.MUTED,false,0,10);
        JSONArray fields=new JSONArray(json);
        for(int i=0;i<fields.length();i++){
            JSONObject field=fields.getJSONObject(i);
            screen.label(sheet,field.getString("question"),17,MobileLayout.INK,true,0,16);
            EditText edit=new EditText(screen);edits.add(edit);
            edit.setHint("填写回答");edit.setTextSize(16);edit.setMaxLines(5);
            edit.setFilters(new InputFilter[]{new InputFilter.LengthFilter(400)});
            JSONArray choices=field.getJSONArray("options");
            for(int j=0;j<choices.length();j++){
                String label=choices.getString(j);
                Button b=screen.button(sheet,label,false,-2,0,8);
                b.setMinimumHeight(screen.dp(44));
                b.setOnClickListener(v->{if(edit.isEnabled()){edit.setText(label);edit.setSelection(edit.length());}});
            }
            screen.add(sheet,edit,-1,-2,0,6);
            final int index=i;
            Button mic=screen.button(sheet,"按住口述回答",false,44,0,4);
            mic.setOnTouchListener((v,e)->touch(mic,index,e));
        }
        dialog=new AlertDialog.Builder(screen).setTitle("Codex 追问").setView(scroll)
            .setPositiveButton("确认提交",null).setNegativeButton("去电脑回答",null)
            .setNeutralButton("停止任务",(d,w)->screen.cancel.performClick()).create();
        dialog.setCanceledOnTouchOutside(false);
        dialog.setOnDismissListener(d->{if(recording!=null)recording.cancel();});
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v->submit());
    }

    private boolean active(){return dialog.isShowing()&&task.active(token);}
    void dismiss(){if(recording!=null)recording.cancel();dialog.dismiss();}
    private void note(String text){
        hint.setText(text);
        Toast.makeText(screen,text,Toast.LENGTH_SHORT).show();
    }
    private void submit(){
        if(!active()||sending)return;
        if(recording!=null||waiting>=0){note("请先核对口述草稿");return;}
        JSONArray replies=new JSONArray();
        for(EditText edit:edits){
            String answer=edit.getText().toString().trim();
            if(answer.isEmpty()){edit.setError("请填写回答");edit.requestFocus();return;}
            replies.put(answer);
        }
        if(!task.answer(token,replies.toString())){note("请缩短回答，或到电脑填写");return;}
        sending=true;hint.setText("正在提交回答…");
        for(EditText edit:edits)edit.setEnabled(false);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
    }
    private boolean touch(Button mic,int index,MotionEvent e){
        int action=e.getActionMasked();
        if(action==MotionEvent.ACTION_DOWN){
            if(!active()||sending||waiting>=0||recording!=null)return true;
            stopPrompt.run();
            final Mixed.Feed clip=new Mixed.Feed();recording=clip;
            mic.setTag(clip);mic.setText("松开生成草稿");
            mic.getParent().requestDisallowInterceptTouchEvent(true);
            Recorder recorder=new Recorder(clip,(level,frames)->{},()->{});
            recorder.start();
            new Thread(()->{
                try{recorder.join();}catch(InterruptedException interrupted){clip.cancel();Thread.currentThread().interrupt();}
                screen.runOnUiThread(()->{
                    if(recording!=clip)return;
                    recording=null;mic.setTag(null);mic.setText("按住口述回答");
                    if(!active())return;
                    if(clip.cancelled){if(!clip.error.isEmpty())note(clip.error);return;}
                    if(!task.dictate(token,index,clip)){note("未收到有效录音，请重试或打字");return;}
                    waiting=index;edits.get(index).setEnabled(false);hint.setText("电脑正在本地转写…");
                });
            },"DraftRecorder").start();
        }else if(recording!=null&&mic.getTag()==recording){
            if(action==MotionEvent.ACTION_UP)recording.release();
            else if(action==MotionEvent.ACTION_CANCEL)recording.cancel();
        }
        return true;
    }
    void draft(int index,String text){
        if(!active()||index!=waiting||index<0||index>=edits.size())return;
        waiting=-1;EditText edit=edits.get(index);edit.setEnabled(true);
        if(text.trim().isEmpty()){note("未听清，原回答已保留");return;}
        edit.setText(text);edit.setSelection(edit.length());
        hint.setText("请核对草稿，修改后点「确认提交」。");
    }
}
