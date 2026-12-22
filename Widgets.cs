using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Diagnostics;
using System.Windows.Input;
using System.Windows.Media.Animation;
partial class JarvisOrb {
 public class Journal54 {
  public List<string> sessions=new List<string>();
  public void Record(long ticks){
   if(kind=="Break"||elapsed<=0)return;
   sessions.Add(new DateTime(ticks,DateTimeKind.Utc).ToLocalTime().ToString("dd MMM HH:mm")+"   "+subject+"   "+chapter+"   "+(int)(elapsed/60)+" min");
   if(sessions.Count>120)sessions.RemoveAt(0);
  }
  public string calendarFile="",briefCity="";
  public long since;
  public double elapsed,today;
  public int minutes=25,target=360,completed;
  public string date="",subject="Physics",chapter="",kind="Timer",notes="";
  public bool done;
  public void Update(DateTime now){
   string key=now.ToLocalTime().ToString("yyyyMMdd");
   double add=since==0?0:Math.Max(0,(now.Ticks-since)/1e7);
   if(date!=key){date=key;today=0;completed=0;}
   if(since==0)return;
   if(kind!="Stopwatch")add=Math.Min(add,Math.Max(0,minutes*60-elapsed));
   long midnight=now.ToLocalTime().Date.ToUniversalTime().Ticks;
   long finish=since+(long)(add*1e7);
   if(kind!="Break")today+=Math.Max(0,add-Math.Max(0,(midnight-since)/1e7));elapsed+=add;
   since=now.Ticks;
   if(kind!="Stopwatch"&&elapsed>=minutes*60){
    Record(finish);done=true;since=0;if(kind!="Break"&&finish>=midnight)completed++;
   }
  }
 }
 Journal54 journal=new Journal54();
 string file54=System.IO.Path.Combine(dir,"stark541.json");
 TextBox minutes54,target54,notes54;Button subject54,kind54,start54,open54;
 StackPanel transport54;TextBlock[] numbers54=new TextBlock[4];Polyline[] traces54=new Polyline[4];
 Queue<double>[] samples54=new Queue<double>[4];
 DateTime sampleTime54,artTime54,gpuStamp541;
 Color artColor54=Colors.Cyan;
 void Read54(){
  try{
   var f=js.Deserialize<Preferences54>(File.ReadAllText(File.Exists(file54)?file54:System.IO.Path.Combine(dir,"stark54.json")));
   if(f.options!=null)opts=f.options;
   if(f.study!=null)journal=f.study;
   if(f.layout!=null&&f.layout.All(c=>c>='0'&&c<48+modules.Length)&&f.layout.Distinct().Count()==f.layout.Length)layout54=f.layout;
  }catch{}
  journal.Update(DateTime.UtcNow);
 }
 public class Preferences54 {public Journal54 study;public string layout;public Dictionary<string,double> options;}
 void Save54(){
  if(checking||preview54)return;
  try{
   Directory.CreateDirectory(dir);
   File.WriteAllText(file54+".tmp",js.Serialize(new Preferences54{study=journal,layout=layout54,options=opts}));
   if(File.Exists(file54))File.Replace(file54+".tmp",file54,null);else File.Move(file54+".tmp",file54);
  }catch{Notify("Could not save dashboard preferences.");}
 }
 void MakeWidgets54(){
  var p=Card54(0);
  for(int i=0;i<4;i++){
   var g=Mount(p,Matrix("87 * 91","50"));
   Label54(g,new[]{"CPU","GPU","RAM","Battery"}[i],17,White54);
   samples54[i]=new Queue<double>();
   traces54[i]=Mount(g,new Polyline{Stroke=ColorOf(i==3?Amber:Ice),StrokeThickness=1.7,Width=133,Height=38},1);
   numbers54[i]=Label54(g,"—",17,Ice);Grid.SetColumn(numbers54[i],2);numbers54[i].HorizontalAlignment=HorizontalAlignment.Right;
  }
  network54=Label54(p,"",15);
  p=Card54(1);
  var row=Row54(p);
  subject54=Btn54(row,journal.subject,()=>{journal.subject=Next54(journal.subject,new[]{"Physics","Chemistry","Mathematics","Other"});SyncStudy54();Save54();});
  kind54=Btn54(row,journal.kind,()=>{journal.kind=Next54(journal.kind,new[]{"Timer","Pomodoro","Stopwatch"});if(journal.kind=="Pomodoro")journal.minutes=25;Study54("reset",0,"","");});
  chapter54=Field54(p,"Current chapter");chapter54.Text=journal.chapter;chapter54.TextChanged+=(s,e)=>{journal.chapter=chapter54.Text;DelaySave54();};
  focus54=Label54(p,"",43,White54);
  row=Row54(p);
  start54=Btn54(row,"Start",()=>Study54(journal.since==0?"resume":"pause",0,"",""));
  Btn54(row,"Reset",()=>Study54("reset",0,"",""));
  Btn54(row,"End",()=>Study54("end",0,"",""));
  row=Row54(p);Label54(row,"Min",14);minutes54=Field54(row,"Session minutes");minutes54.Width=70;
  Label54(row,"Daily min",14);target54=Field54(row,"Daily goal (minutes)");target54.Width=76;
  minutes54.LostFocus+=(s,e)=>ReadMinutes54();target54.LostFocus+=(s,e)=>ReadMinutes54();
  stats54=Label54(p,"",15,Ice);goal54=Mount(p,new ProgressBar{Height=5,Foreground=ColorOf(Ice),Background=ColorOf("#193C50"),BorderThickness=new Thickness(0),Margin=Gap(5,7)});
  SyncStudy54();
  p=Card54(2);
  job54=Label54(p,"",18,White54);job54.MinHeight=52;job54.MaxHeight=206;job54.TextTrimming=TextTrimming.CharacterEllipsis;
  work54=Mount(p,new ProgressBar{Height=3,Foreground=ColorOf(Amber),Background=ColorOf("#153447"),BorderThickness=new Thickness(0),Margin=Gap(5,10)});
  cancel54=Btn54(p,"Cancel current task",()=>Post("silence"));
  p=Card54(3);
  cover54=Mount(p,new Image{Height=140,Stretch=Stretch.Uniform});
  song54=Label54(p,"",18,White54);song54.MaxHeight=74;song54.TextTrimming=TextTrimming.CharacterEllipsis;
  open54=Btn54(p,"Open Apple Music",()=>{try{Process.Start("explorer.exe",@"shell:AppsFolder\AppleInc.AppleMusicWin_nzyj5cx40ttqa!App");}catch{Notify("Apple Music is unavailable.");}});
  transport54=Mount(p,new StackPanel());
  progress54=Label54(transport54,"",15,Amber);
  seek54=Mount(transport54,new Slider{IsMoveToPointEnabled=true,ToolTip="Seek"});
  SeekBind54(seek54,()=>Write(js.Serialize(new{kind="music",action="seek",pos_s=(int)seek54.Value})));
  row=Row54(transport54);row.HorizontalAlignment=HorizontalAlignment.Center;
  Btn54(row,"Prev",()=>Post("music","","previous"));play54=Btn54(row,"Play",()=>Post("music","","toggle"));Btn54(row,"Next",()=>Post("music","","next"));
  Label54(p,"System volume",14);
  vol54=Mount(p,new Slider{Maximum=100,IsMoveToPointEnabled=true,ToolTip="System volume"});
  SeekBind54(vol54,()=>Write(js.Serialize(new{kind="volume",action="set",value=(int)vol54.Value})));
  notes54=Field54(Card54(4),"Local notes");notes54.Text=journal.notes;notes54.AcceptsReturn=true;notes54.TextWrapping=TextWrapping.Wrap;notes54.Height=210;notes54.VerticalScrollBarVisibility=ScrollBarVisibility.Auto;notes54.TextChanged+=(s,e)=>{journal.notes=notes54.Text;DelaySave54();};
  Mount(Card54(5),new Calendar());
  Btn54((StackPanel)cards["Study"].Child,"JEE study plan   ›",()=>StudyPlan541(true));
 }
 Button cancel54;TextBlock network54;
 void SeekBind54(Slider slider,Action act){
  Action send=()=>{if(ready&&!checking)try{act();}catch{Notify("Control unavailable.");}};
  slider.PreviewMouseLeftButtonUp+=(s,e)=>send();slider.KeyUp+=(s,e)=>{if(e.Key==Key.Left||e.Key==Key.Right||e.Key==Key.Up||e.Key==Key.Down)send();};
 }
 string Next54(string s,string[] list){return list[(Array.IndexOf(list,s)+1)%list.Length];}
 void ReadMinutes54(){
  int n;
  if(journal.since==0&&journal.elapsed==0&&int.TryParse(minutes54.Text,out n)&&n>0&&n<=1440)journal.minutes=n;
  if(int.TryParse(target54.Text,out n)&&n>0&&n<=1440)journal.target=n;
  SyncStudy54();Save54();
 }
 void SyncStudy54(){
  if(minutes54==null)return;
  minutes54.Text=journal.minutes.ToString();target54.Text=journal.target.ToString();subject54.Content=journal.subject;kind54.Content=journal.kind;
  chapter54.Text=journal.chapter;
 }
 string Study54(string action,int mins,string subject,string chapter){
  var now=DateTime.UtcNow;journal.Update(now);
  if(action=="reset"&&journal.kind=="Break"){journal.kind="Pomodoro";journal.minutes=25;}
  if(action=="start"||action=="reset"){journal.elapsed=0;journal.done=false;journal.since=0;}
  if(action=="start"){
   journal.kind="Timer";if(mins>0)journal.minutes=Math.Min(1440,mins);
   if(subject!="")journal.subject=subject;journal.chapter=chapter;
  }
  if(action=="pause"||action=="end")journal.since=0;
  if(action=="end"&&!journal.done&&journal.elapsed>0){journal.Record(now.Ticks);journal.done=true;if(journal.kind!="Break")journal.completed++;}
  if(action=="resume"||action=="start"){
   if(journal.done){if(journal.kind=="Pomodoro"){journal.kind="Break";journal.minutes=5;}else if(journal.kind=="Break"){journal.kind="Pomodoro";journal.minutes=25;}journal.elapsed=0;journal.done=false;}
   journal.since=now.Ticks;
  }
  SyncStudy54();Save54();
  return action=="today"?"Studied today: "+(int)(journal.today/60)+" minutes.":journal.subject+" · "+(journal.done?"Finished":journal.since!=0?"Running":journal.elapsed>0?"Paused":"Ready")+" · "+FmtSec((int)journal.elapsed);
 }
 void Sample54(bool gpu){
  if(numbers54[0]==null)return;
  if(!gpu)sampleTime54=DateTime.UtcNow;else gpuStamp541=DateTime.UtcNow;
  double[] v={telCpu,telGpu,telRam,telBatPct};
  for(int i=0;i<4;i++){
   if((i==1)!=gpu)continue;
   var q=samples54[i];if(v[i]<0)continue;
   if(q.Count==32)q.Dequeue();q.Enqueue(v[i]);
   var points=new PointCollection();int x=32-q.Count;
   foreach(double n in q)points.Add(new Point(x++*4.2,36-n*.34));
   traces54[i].Points=points;
  }
 }
 void UpdateStudy54(){
  bool running=journal.since!=0;journal.Update(DateTime.UtcNow);
  if(running&&journal.done){Save54();Notify(journal.kind=="Break"?"Break complete.":"Focus session complete.");}
 }
 void Refresh54(){
  var now=DateTime.UtcNow;
  UpdateStudy54();
  var j=journal;
  double secs=j.kind=="Stopwatch"?j.elapsed:Math.Max(0,j.minutes*60-j.elapsed);
  focus54.Text=FmtSec((int)Math.Ceiling(secs));
  start54.Content=j.done?(j.kind=="Pomodoro"?"Break":j.kind=="Break"?"Focus":"Again"):j.since!=0?"Pause":j.elapsed>0?"Resume":"Start";
  minutes54.IsEnabled=j.elapsed==0&&j.since==0&&j.kind=="Timer";kind54.IsEnabled=j.since==0;
  stats54.Text="Today   "+(int)(j.today/60)+" / "+j.target+" min     ·     "+j.completed+" sessions";
  goal54.Value=Math.Min(100,j.today/(j.target*.6));
  link54.Text=ready?"●   ENGINE ONLINE":failed?"○   DISCONNECTED":"○   CONNECTING";link54.Foreground=ColorOf(ready?"#22E6A1":Amber);
  time54.Text=DateTime.Now.ToString("ddd, dd MMM     HH:mm:ss");
  headline54.Text=preset54=="Focus"?j.subject+"   /   "+focus54.Text:preset54=="Ambient"?DateTime.Now.ToString("HH:mm"):"";
  state54.Text=(ready?EffectiveVisualState():failed?"disconnected":"connecting").ToUpperInvariant()+"    /    "+(!mic?"MIC OFF":voice=="ready"?"MIC READY":"MIC "+voice.ToUpperInvariant());
  mute54.Content=mic?"Mute":"Enable";talk54.Content=failed?"Retry":"Talk";
  var text=String.Join(history54?"\n\n":"\n",history.Skip(history54?0:Math.Max(0,history.Count-(history.LastOrDefault()!=null&&history.Last()[0]=="You"?1:2))).Select(h=>(h.Length>2?h[2]+"  ":"")+h[0]+"    "+h[1]));
  if(state=="listening"&&sttPartial!="")text+="\n"+sttPartial;
  if(notice!="")text+="\n"+notice;
  if(failed)text="Connection unavailable. Select Retry.";
  if(text.Length==0)text=ready?"What would you like to do?":"Connecting to Jarvis…";
  if(text!=last54){last54=text;dialog54.Text=text;dialog54.ScrollToEnd();if(text.Length>220&&preset54=="Command"&&sheet.Visibility!=Visibility.Visible)Layout54("Conversation");}
  bool live=ready&&(now-sampleTime54).TotalSeconds<8;
  double[] vals={telCpu,telGpu,telRam,telBatPct};
  for(int i=0;i<4;i++){
   numbers54[i].Text=!live||vals[i]<0||(i==1&&(now-gpuStamp541).TotalSeconds>14&&!preview54)?"—":vals[i].ToString("0")+"%"+(i==3&&telBatPlug?" AC":"");
   traces54[i].Opacity=live?1:0;
  }
  network54.Text=live?telRamUsed+" / "+telRamTot+" GB     ·     "+(telNetKbps>=0?telNetKbps.ToString("0")+" KB/s":"—"):(ready?"Waiting for fresh readings…":"Connect to Mark II for readings");
  bool busy=state=="executing"||state=="thinking";
  cancel54.IsEnabled=busy;work54.IsIndeterminate=busy&&!Reduced54;
  cancel54.Visibility=busy?Visibility.Visible:Visibility.Collapsed;
  work54.Visibility=cancel54.Visibility;
  job54.Text=busy?((activeTask.StartsWith("Standby")?"":activeTask)+"\n"+String.Join("\n",auroraTaskItems.Skip(Math.Max(0,auroraTaskItems.Count-4)).Select(x=>(x[0]=="done"?"✓   ":x[0]=="failed"?"!   ":"›   ")+x[1]))).Trim():state=="interrupted"?"Interrupted":auroraTaskItems.Count>0&&auroraTaskItems.Last()[0]=="done"?"Task ended\n"+auroraTaskItems.Last()[1]:"No active task";
  if(busy&&job54.Text=="")job54.Text=state=="thinking"?"Thinking…":"Working…";
  bool apple=track!=""&&mediaAppName=="Apple Music";
  transport54.Visibility=apple?Visibility.Visible:Visibility.Collapsed;open54.Visibility=apple?Visibility.Collapsed:Visibility.Visible;
  cover54.Visibility=apple&&currentAlbumBitmap!=null?Visibility.Visible:Visibility.Collapsed;
  if(cover54.Source!=currentAlbumBitmap){
   cover54.Source=currentAlbumBitmap;
   if(currentAlbumBitmap!=null){Color secondary;AuroraOrbEngine.ExtractAlbumPalette(currentAlbumBitmap,out artColor54,out secondary);
    if(!Reduced54)cover54.BeginAnimation(OpacityProperty,new DoubleAnimation(.2,1,TimeSpan.FromSeconds(.4)));}
  }
  song54.Text=apple?track+"\n"+artist+(album54==""?"":"   /   "+album54):"No Apple Music track";
  play54.Content=playing?"Pause":"Play";
  seek54.Maximum=Math.Max(1,mediaDurS);seek54.IsEnabled=mediaDurS>0;
  if(!seek54.IsMouseCaptureWithin&&!seek54.IsKeyboardFocusWithin)seek54.Value=mediaPosS+(playing?Math.Max(0,Math.Min(5,(DateTime.UtcNow-artTime54).TotalSeconds)):0);
  progress54.Text=(playing?"●   Playing     ":"Paused     ")+FmtSec((int)seek54.Value)+"   /   "+FmtSec(mediaDurS);
  vol54.IsEnabled=sysVol>=0;if(!vol54.IsMouseCaptureWithin&&!vol54.IsKeyboardFocusWithin)vol54.Value=Math.Max(0,sysVol);
  if(phase541!=""&&!busy)job54.Text=phase541;else if(phase541!="")job54.Text=Duration541()+"\n"+job54.Text;
  if(Option("fold3",false))transport54.Visibility=open54.Visibility=cover54.Visibility=Visibility.Collapsed;
  if(screenText54!=null&&sheet.Visibility==Visibility.Visible)screenText54.Text=screenTarget54+"\n"+activeTask+"\n"+text;
 }
}

