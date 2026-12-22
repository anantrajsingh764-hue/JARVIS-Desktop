using System;
using System.Linq;
using System.IO;
using System.Diagnostics;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 void StudyPlan541(bool fetch){
  var p=Sheet54("JEE   /   Study plan");page541="study";
  Label54(p,Countdown541(),20,White54);Label54(p,Plan541(),16,Ice);
  Link541(p,"NTA   /   2027 bulletin ↗","https://cdnbbsr.s3waas.gov.in/s3f8e59f4b2fe7c5705bf878bbd494ccdf/uploads/2026/10/202610241890224107.pdf");
  var d=Data541("study");
  if(d!=null&&d.ContainsKey("today_seconds")){
   Label54(p,"TODAY   /   "+Val(d,"today_clock")+"     ·     YPT   /   "+Val(d,"ypt_clock"),17,Ice);
   Label54(p,"YPT Day view   /   "+Val(d,"ypt_last_sync"));
  }
  var week=SubDict60(d,"week");
  var by=SubDict60(week,"by_subject_minutes");
  if(by.Count>0){
   Label54(p,"LAST 7 DAYS   /   "+Val(week,"weekly_minutes")+" MIN",14,Ice);
   foreach(var sub61 in new[]{"Physics","Chemistry","Mathematics"})
    Bar61(p,sub61+"    "+Num61(by,sub61)+" min",Num61(by,sub61),Num61(week,"weekly_minutes"),Ice);
  }
  foreach(var rec in Rows541(d,"revision_priorities")){
   Label54(p,Val(rec,"focus")+"    "+Val(rec,"minutes")+" min",15,Ice);
   Label54(p,Val(rec,"evidence"));
  }
  Label54(p,"REVISION   /   CHAPTER OR MOCK",15,Amber);
  var title=Field54(p,"Chapter or mock name");
  var row=Row54(p);string subject=journal.subject=="Other"?"Physics":journal.subject;
  var sub=Btn54(row,subject,()=>{});sub.Click+=(s,e)=>{subject=Next54(subject,new[]{"Physics","Chemistry","Mathematics"});sub.Content=subject;};
  var due=Field54(row,"Due date YYYY-MM-DD");due.Text=DateTime.Today.ToString("yyyy-MM-dd");due.Width=145;
  Btn54(row,"Plan",()=>{
   DateTime date;if(title.Text.Trim()==""||!DateTime.TryParseExact(due.Text,"yyyy-MM-dd",null,System.Globalization.DateTimeStyles.None,out date)){Notify("Enter a chapter and YYYY-MM-DD.");return;}
   Request541(new{kind="service541",section="study",action="task",title=title.Text.Trim(),subject,due=due.Text});
  });
  Label54(p,"CHAPTER PRACTICE   /   PYQ",15,Amber);
  var practice=Row54(p);
  var attempted=Field54(practice,"Attempted");attempted.Width=100;
  var correct=Field54(practice,"Correct");correct.Width=100;
  Btn54(practice,"Log practice",()=>{
   int n,c;
   if(title.Text.Trim()==""||!int.TryParse(attempted.Text,out n)||!int.TryParse(correct.Text,out c)||n<1||c<0||c>n){
    Notify("Enter a chapter, attempts and correct answers.");return;
   }
   Request541(new{kind="service541",section="study",action="pyq",title=title.Text.Trim(),subject,attempted=n,correct=c});
  });
  foreach(var chapter in Rows541(week,"tracked_chapters")){
   var mastery=Num61(chapter,"accuracy_pct");
   string caption=Val(chapter,"subject")+"   /   "+Val(chapter,"chapter")+"    "+Val(chapter,"pyq_correct")+"/"+Val(chapter,"pyq_attempted");
   Bar61(p,caption,mastery,100,mastery<50?"#FF826A":mastery<75?Amber:"#65EAC2");
   if(Val(chapter,"next_revision")!="")Label54(p,"Next revision    "+Val(chapter,"next_revision"));
  }
  Label54(p,"MOCK SCORE   /   300     ·     MISTAKES BY CHAPTER",14,Amber);
  row=Row54(p);var score=Field54(row,"Score");score.Width=72;var weak=Field54(row,"Weak chapters, comma separated");weak.Width=245;
  Btn54(row,"Log mock",()=>{
   int n;if(!int.TryParse(score.Text,out n)||n< -75||n>300||title.Text.Trim()==""){Notify("Enter a mock name above and a score from −75 to 300.");return;}
   Request541(new{kind="service541",section="study",action="mock",title=title.Text,score=n,weak=weak.Text});
  });
  Label54(p,"PENDING REVISION",16,Ice);
  foreach(var task in Rows541(d,"pending_tasks")){
   Label54(p,Val(task,"subject")+"   /   "+Val(task,"chapter"),17,White54);
   Btn54(p,"Mark done    ·    "+Val(task,"due_date"),()=>Request541(new{kind="service541",section="study",action="done",key=Val(task,"id")}));
  }
  Label54(p,"MOCK HISTORY",16,Ice);
  foreach(var m in Rows541(d,"recent_mocks").Reverse())Bar61(p,Val(m,"name")+"   /   "+Val(m,"percent")+"%",Num61(m,"percent"),100,Ice);
  foreach(var mock in Rows541(d,"recent_mocks").Reverse())Label54(p,Val(mock,"date")+"   "+Val(mock,"name")+"    "+Val(mock,"score")+" / "+Val(mock,"max_score")+"\n"+Values541(mock,"weak_chapters"));
  Label54(p,"FOCUS HISTORY",16,Ice);
  foreach(var entry in journal.sessions.AsEnumerable().Reverse().Take(20))Label54(p,entry);
  if(fetch)Fetch541("study");
 }
 void Export541(string name,string text){
  try{
   var path=System.IO.Path.Combine(dir,name+"-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+".txt");
   File.WriteAllText(path,text);MessageBox.Show(centre,"Saved to "+path,"Local export");
  }catch{Notify("Could not save local report.");}
 }
 bool Confirm541(string question){return MessageBox.Show(centre,question,"Confirm",MessageBoxButton.YesNo,MessageBoxImage.Warning,MessageBoxResult.No)==MessageBoxResult.Yes;}
 void Memory541(bool fetch){
  var p=Sheet54("Memory   /   Local");page541="memory";var d=Data541("memory");
  Label54(p,Plan541(),16,Ice);Label54(p,"Saved facts   /   Sensitive entries omitted",17,White54);
  if(d.ContainsKey("error"))Label54(p,Val(d,"error"),16,Amber);
  if(!d.ContainsKey("rows"))Label54(p,"Waiting for memory store…");
  var rows=Rows541(d,"rows").ToList();
  var actions=Row54(p);
  Btn54(actions,"Export visible facts",()=>Export541("facts",String.Join("\n",rows.Select(x=>Val(x,"value")))));
  Btn54(actions,"Clear saved memory",()=>{
   if(Confirm541("Erase all saved Mark II facts, preferences, conversations, recent apps, music and projects, including hidden entries? This cannot be undone."))Request541(new{kind="service541",section="memory",action="clear"});
  });
  foreach(var fact in rows){
   var edit=Field54(p,"Saved fact");edit.Text=Val(fact,"value");edit.TextWrapping=TextWrapping.Wrap;
   var row=Row54(p);
   Btn54(row,"Save correction",()=>Request541(new{kind="service541",section="memory",action="edit",key=Val(fact,"key"),value=edit.Text}));
   Btn54(row,"Delete",()=>{if(Confirm541("Delete this fact?"))Request541(new{kind="service541",section="memory",action="delete",key=Val(fact,"key")});});
  }
  Label54(p,"RECENT CONTEXT   /   PROJECTS & APPS",15,Ice);
  if(d.ContainsKey("context"))foreach(var item in (System.Collections.IEnumerable)d["context"])Label54(p,item.ToString());
  if(fetch)Fetch541("memory");
 }
 string Diagnostic541(){
  using(var proc=Process.GetCurrentProcess()){
   return "JARVIS 6.5.1 FUSION    /    "+DateTime.Now.ToString("g")+"\nBackend    "+health541+
    "\nVoice    "+(voice=="ready"?"Ready":mic?"Unavailable or warming":"Disabled")+"    /    TTS "+(state=="speaking"?"Speaking":"Inactive")+
    "\nMedia    "+(mediaAppName=="Apple Music"&&track!=""?"Apple Music":"No confirmed Apple Music track")+
    "\nLast issue    "+lastFailure541+"    /    Recovery "+recoveries+" of 3\n"+usage541+
    "\nFrontend    "+(proc.WorkingSet64/1048576)+" MiB     ·     "+proc.HandleCount+" handles\n"+Health541()+
    "\nCapture exclusion    "+excluded54+"    /    Shortcut    "+shortcut54+"\n"+String.Join("\n",events541.AsEnumerable().Reverse().Take(6));
  }
 }
 TextBlock diagnostics541;
 void Diagnostics541(){
  var p=Sheet54("Diagnostics");page541="diagnostics";Fetch541("usage");
  diagnostics541=Label54(p,"",17,White54);UpdateDiagnostics541();
  var row=Row54(p);Btn54(row,"Test microphone",()=>Fetch541("microphone")).ToolTip="Check the running listener and input stream without opening the microphone again";
  Btn54(row,"Test speaker",()=>Request541(new{kind="service541",section="speak",text="Jarvis speaker test."}));
  Btn54(row,"Test media",()=>{Log541("Media status requested");Post("music");});
  Btn54(p,"Reset stuck task",()=>{Post("silence");Log541("Stop requested");});
  Btn54(p,"Restart backend",()=>{if(Confirm541("Stop active work and restart the engine?")){recoveries=0;Start(true);}});
  Btn54(p,"Export diagnostic report",()=>Export541("diagnostics",Diagnostic541()));
  Btn54(p,"Open local data",()=>Process.Start(dir));
  var logs=System.IO.Path.Combine(root,"logs");if(Directory.Exists(logs))Btn54(p,"Open backend logs",()=>Process.Start(logs));
 }
 void UpdateDiagnostics541(){
  diagnostics541.Text=Val(Data541("microphone"),"state")+"\nProvider   "+(preview54?"Preview":provider)+"\n"+Diagnostic541()+"\n"+Duration541()+(operation541==""?"":"   /   "+operation541);
 }
 string Duration541(){
  return phase541+((phase541=="Understanding"||phase541=="Executing"||phase541=="Verifying playback"||phase541=="Planning"||phase541=="Verifying"||phase541=="Recovering")&&operation541!=""?"   ·   "+(int)Math.Max(0,(DateTime.UtcNow-started541).TotalSeconds)+" s":"");
 }
 void Settings541(){
  Layout54("Command");var p=Sheet54("Settings    /    6.5.1 FUSION");
  page541="settings";Label54(p,"INTELLIGENCE",15,Amber);
  Btn54(p,"API usage    /    Cloud policy",()=>Cortex60("api",true));
  Btn54(p,"Command palette    /    Ctrl + Alt + "+(char)Opt54("Palette key",75),Palette61);
  Btn54(p,"Change palette shortcut    /    K · P · U",()=>{opts["Palette key"]=Opt54("Palette key",75)==75?80:Opt54("Palette key",75)==80?85:75;Bind54();Save54();Settings541();});
  Btn54(p,"CORTEX   /   World · Memory · Goals",()=>Cortex60("world",true));
  Btn54(p,"Daily & evening briefing",BriefOptions541);
  Btn54(p,"Study   /   JEE and mock tests",()=>StudyPlan541(true));
  Btn54(p,"Privacy   /   Local memory",()=>Memory541(true));
  Btn54(p,"Diagnostics   /   Engine and devices",Diagnostics541);
  Label54(p,"STARK",15,Amber);
  Btn54(p,"Appearance   /   Voice   /   Performance",Settings54);
  Btn54(p,"Dashboard layout",Widgets54);
  Flag54(p,"Music reaction",true);Flag54(p,"Album colours",true);
  Label54(p,"DESKTOP AUTOMATION",15,Amber);
  Label54(p,"Navigation hides Stark and checks the target window. Stop cancels work without retrying the action.");
  Label54(p,"INTEGRATIONS",15,Amber);
  Btn54(p,"Local calendar   /   Link .ics",Calendar541);
  Label54(p,"Local scheduler   ·   Mark II study store\n"+(mediaAppName=="Apple Music"&&track!=""?"Apple Music connected":"No verified Apple Music track")+"\nNo live calendar account connected.");
  Btn54(p,"Quit Jarvis",Quit);
 }
 void BriefOptions541(){
  var p=Sheet54("Briefing preferences");
  foreach(var key in new[]{"Startup briefing","Morning narration only","Weather","News","Calendar","JEE preparation","System health","Music","Suggestions"})Flag54(p,key,true);
  Label54(p,"Forecast city   /   Empty uses Mark II",15,Ice);
  var city=Field54(p,"City, country");city.Text=journal.briefCity;city.MaxLength=80;
  Btn54(p,"Save forecast location",()=>{journal.briefCity=city.Text.Trim();Save54();reports.Remove("weather");if(Option("Weather"))Fetch541("weather",true);Notify("Briefing location saved.");});
  Flag54(p,"Auto narration",false);Flag54(p,"Evening summary",false);
  Range54(p,"Evening hour",19,0,23,1);Range54(p,"Quiet from",22,0,23,1);Range54(p,"Quiet until",7,0,23,1);
  Label54(p,"0 English    /    1 हिन्दी    /    2 Hinglish");
  Range54(p,"Language",0,0,2,1);
  Label54(p,"0 Quick    /    1 Standard    /    2 Detailed");
  Range54(p,"Detail",1,0,2,1);
  Btn54(p,"Preview evening",()=>Brief541(true));Btn54(p,"Open briefing",()=>{LoadBrief541(false);Brief541(false);});
 }
 void Widgets541(){
  string[] names={"Briefing","Study plan","Schedule","Timeline","Weather","Headlines"};
  for(int i=6;i<12;i++){
   int n=i;var p=Card54(i);summaries[i]=Label54(p,"",16,White54);
   Btn54(p,names[i-6]+"   ›",()=>{if(n==7)StudyPlan541(true);else if(n==9)Diagnostics541();else{LoadBrief541(false);Brief541(false);}});
  }
  foreach(var kv in cards){
   var card=kv.Value;int index=Array.IndexOf(modules,kv.Key);string sizeKey="size"+index,hide="fold"+index;
   var content=(StackPanel)card.Child;var header=(Grid)content.Children[0];
   header.Cursor=Cursors.SizeAll;
   Point origin=new Point();header.PreviewMouseLeftButtonDown+=(s,e)=>origin=e.GetPosition(board);
   header.PreviewMouseMove+=(s,e)=>{if(e.LeftButton==MouseButtonState.Pressed&&(e.GetPosition(board)-origin).Length>8&&header.IsMouseOver&&preset54=="Command"&&card.Parent is StackPanel)DragDrop.DoDragDrop(header,new DataObject("Jarvis541",index),DragDropEffects.Move);};
   card.AllowDrop=true;
   card.Drop+=(s,e)=>{
    if(!e.Data.GetDataPresent("Jarvis541"))return;
    int from=layout54.IndexOf((char)(48+(int)e.Data.GetData("Jarvis541"))),to=layout54.IndexOf((char)(48+index));
    if(from<0||to<0)return;
    var order=layout54.ToCharArray();char temp=order[from];order[from]=order[to];order[to]=temp;
    layout54=new string(order);Save54();Layout54("Command");
   };
   Action fold=()=>{for(int k=1;k<content.Children.Count;k++)content.Children[k].Visibility=Option(hide,false)?Visibility.Collapsed:Visibility.Visible;};
   header.MouseRightButtonUp+=(s,e)=>{opts[hide]=Option(hide,false)?0:1;fold();Save54();};
   if(Option(hide,false))fold();
   content.LayoutTransform=new ScaleTransform(Opt54(sizeKey,1),Opt54(sizeKey,1));
  }
 }
 DateTime nextStudyRead632=DateTime.MinValue;
 void UpdateCards541(){
  if(!summaries.ContainsKey(6))return;
  summaries[6].Text=Greeting541();summaries[7].Text=Countdown541();
  if(ready&&!checking&&full54&&!hidden54){
   var totals632=Data541("study");
   if(totals632!=null&&Val(totals632,"study_date")==DateTime.Today.ToString("yyyy-MM-dd",System.Globalization.CultureInfo.InvariantCulture))
    summaries[7].Text+="\nToday  "+Val(totals632,"today_clock")+"    /    YPT  "+Val(totals632,"ypt_clock");
   if(DateTime.UtcNow>=nextStudyRead632&&page541!="study"){
    nextStudyRead632=DateTime.UtcNow.AddSeconds(60);Fetch541("study");
   }
  }
  summaries[8].Text=Agenda541(false);
  summaries[9].Text=String.Join("\n",events541.AsEnumerable().Reverse().Take(6));summaries[10].Text=Weather541();
  summaries[11].Text=String.Join("\n\n",Rows541(Data541("news"),"rows").Take(3).Select(x=>Val(x,"title")));
  if(page541=="brief"&&liveHealth541!=null)liveHealth541.Text=Health541();
  if(page541=="diagnostics")UpdateDiagnostics541();
 }
}

