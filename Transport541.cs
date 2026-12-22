using System;
using System.IO;
using System.Diagnostics;
using System.Text;
using System.Threading.Tasks;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Windows.Threading;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 BlockingCollection<string> outgoing;
 bool retiring;
 int recoveries,missed;
 string phase541="",operation541="",health541="Starting",usage541="No usage report",lastFailure541="None";
 DateTime started541,lastReply541,stageChanged541=DateTime.UtcNow,lastAudio541;
 bool audioRecovered541;
 List<string> events541=new List<string>();
 DispatcherTimer pulse541=new DispatcherTimer{Interval=TimeSpan.FromSeconds(6)};
 void Log541(string label){
  events541.Add(DateTime.Now.ToString("HH:mm:ss")+"    "+label);
  if(events541.Count>30)events541.RemoveAt(0);
 }
 void OpenPipe541(Process p,int epoch){
  var q=outgoing=new BlockingCollection<string>(48);
  Task.Factory.StartNew(()=>{
   try{
    var stream=p.StandardInput.BaseStream;
    foreach(var data in q.GetConsumingEnumerable()){
     var bytes=Encoding.UTF8.GetBytes(data+"\n");
     stream.Write(bytes,0,bytes.Length);stream.Flush();
    }
    stream.Close();
   }catch(Exception){if(!Dispatcher.HasShutdownStarted)Dispatcher.BeginInvoke(new Action(()=>{if(id==epoch&&!closing)Recover541("Pipe closed");}));}
  },TaskCreationOptions.LongRunning);
 }
 void Write(string data){
  if(outgoing==null||!outgoing.TryAdd(data))throw new IOException("Command queue unavailable");
 }
 void StopEngine(){
  id++;var p=engine;engine=null;var q=outgoing;outgoing=null;
  if(p==null)return;
  if(q!=null){
   string discarded;while(q.TryTake(out discarded)){}
   q.TryAdd("{\"kind\":\"quit\"}");q.CompleteAdding();
  }
  Action retire=()=>{
   try{if(!p.WaitForExit(2600)){p.Kill();p.WaitForExit(1600);}}catch{}
   finally{p.Dispose();}
  };
  if(closing){retire();return;}
  retiring=true;ready=false;health541="Reconnecting";
  Task.Run(retire).ContinueWith(t=>Dispatcher.BeginInvoke(new Action(()=>{
   retiring=false;if(!closing)Start(true);
  })));
 }
 void Recover541(string why){
  if(closing||checking||retiring||health541=="Retry pending")return;
  Task.Run(()=>Record632("backend recovery "+why));
  lastFailure541=why;ready=false;failed=true;Log541(why);
  if(hidden54)Dispatch54("nav_show",new Dict());
  if(recoveries>=3){health541="Manual restart needed";return;}
  health541="Retry pending";int epoch=id;
  Later(1000<<recoveries++,()=>{if(!closing&&epoch==id)Start(true);});
 }
 void Watch541(){
  pulse541.Tick+=(s,e)=>{
   if(retiring||closing||failed||engine==null)return;
   if(++missed>(ready?4:16)){Recover541("Heartbeat missed");return;}
   var now=DateTime.UtcNow;
   if(ready&&state=="listening"&&(now-stageChanged541).TotalSeconds>120){Recover541("Microphone timeout");return;}
   if(ready&&state=="thinking"&&operation541==""&&(now-stageChanged541).TotalSeconds>100){Recover541("Recognition timeout");return;}
   if(ready&&state=="speaking"&&(now-stageChanged541).TotalSeconds>180&&(now-lastAudio541).TotalSeconds>45){Recover541("Silent TTS timeout");return;}
   if(ready)try{Write("{\"kind\":\"ping\"}");}catch{Recover541("Pipe busy");}
  };pulse541.Start();
 }
 bool Monitor541(string k,Dict d){
  if(k=="health632"){lastFailure541="Voice or microphone unavailable";Log541(lastFailure541);Task.Run(()=>Record632("voice device error"));return true;}
  if(k=="state"&&Val(d,"state")=="interrupted"){phase541="Interrupted";Log541(phase541);}
  if(k=="level")lastAudio541=DateTime.UtcNow;
  if(k=="state"&&Val(d,"state")!=state){
   stageChanged541=DateTime.UtcNow;
   if(Val(d,"state")=="listening"){operation541="";phase541="Listening";Log541(phase541);}
   if(Val(d,"state")=="thinking"&&phase541=="Listening")phase541="Transcribing";
   if(Val(d,"state")=="idle"&&phase541=="Cancelling")phase541="Cancelled";
   if(Val(d,"state")=="idle"&&(phase541=="Listening"||phase541=="Transcribing"))phase541="";
  }
  if(k=="voice"&&Val(d,"status")=="ready")audioRecovered541=false;
  if(k=="voice"&&Val(d,"status")=="error"&&mic&&!checking&&!audioRecovered541){
   lastFailure541="Voice device failed";int epoch=id;
   Later(8000,()=>{if(!closing&&epoch==id&&mic&&voice=="error"&&state=="idle"&&!audioRecovered541){
    audioRecovered541=true;Recover541("Voice device retry");
   }});
  }
  if(k=="notice"&&phase541=="Cancelled"){lastFailure541=phase541;}
  if(k=="ready"||k=="pong"){
   if(k=="pong"&&(!ready||failed||retiring))return true;
   missed=0;health541="Connected";
   if(k=="pong"){if((DateTime.UtcNow-lastReply541).TotalSeconds>90)recoveries=0;return true;}
   lastReply541=DateTime.UtcNow;phase541="";operation541="";
  }
  if(k=="wedged"){Recover541("Cancellation timeout");return true;}
  if(k=="operation"){
   phase541=Val(d,"stage");operation541=Val(d,"uid");
   started541=DateTimeOffset.FromUnixTimeMilliseconds(Convert.ToInt64(d["started"])).UtcDateTime;
   if(phase541=="Timed out"||phase541=="Failed"||phase541=="Review response")lastFailure541=phase541;
   if(phase541=="Completed"||phase541=="Failed"||phase541=="Cancelled"||phase541=="Response ready"||phase541=="Review response"||phase541=="Timed out"){
    execProgress=phase541=="Completed"?100:0;
    operation541="";
   }
   Log541(phase541);StarkSyncIntel();return true;
  }
  if(k=="api_usage"&&d.ContainsKey("today")){
   var a=d["today"] as Dict;if(a!=null)usage541=Val(a,"calls")+" requests   ·   "+Val(a,"measured_tokens")+" measured tokens   ·   "+Val(a,"errors")+" errors";
  }
  if(k=="heard"){phase541="Understanding";sttPartial="";auroraTaskItems.Clear();}
  if(k=="reply"&&phase541=="Response ready"){phase541="Reply delivered";Log541(phase541);}
  if(k=="ai"&&d.ContainsKey("issues")&&System.Text.RegularExpressions.Regex.IsMatch(js.Serialize(d["issues"]),"429|rate limit|quota",System.Text.RegularExpressions.RegexOptions.IgnoreCase)){lastFailure541="Provider rate limit or quota";Log541(lastFailure541);}
  if(k=="nav_hide"&&(True(d,"music")||True(d,"visual632"))){
   PassFocus();
   Dispatcher.BeginInvoke(DispatcherPriority.ContextIdle,new Action(()=>{
    if(!IsVisible&&!(centre!=null&&centre.IsVisible)&&!auroraPanelShown&&!auroraCompactShown&&ready)
     try{Write("{\"kind\":\"parked\"}");}catch{}
   }));
  }
  return false;
 }
}

