using System;
using System.Collections.Generic;
using System.Linq;
using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 Dictionary<string,Dict> reports=new Dictionary<string,Dict>();
 Dictionary<int,TextBlock> summaries=new Dictionary<int,TextBlock>();
 string disk541="Storage pending",net541="Network pending",page541="",nextAlert="";
 DateTime lastBriefCheck=DateTime.MinValue;
 bool startedBrief,evening541,autoRead;
 bool Option(string name,bool fallback=true){return Opt54(name,fallback?1:0)>0;}
 Dict Data541(string name){Dict value;return reports.TryGetValue(name,out value)?value:new Dict();}
 static IEnumerable<Dict> Rows541(Dict d,string key){
  var rows=d.ContainsKey(key)?d[key] as System.Collections.IEnumerable:null;
  if(rows!=null)foreach(var x in rows)if(x is Dict)yield return (Dict)x;
 }
 static string Values541(Dict d,string key){
  var rows=d.ContainsKey(key)?d[key] as System.Collections.IEnumerable:null;
  return rows==null?"":String.Join(", ",rows.Cast<object>().Select(x=>x.ToString()));
 }
 void Request541(object data){
  if(checking||preview54)return;
  if(!ready){Notify("Waiting for Mark II");return;}
  try{Write(js.Serialize(data));}catch{Notify("Backend unavailable");}
 }
 void Fetch541(string section,bool refresh=false){Request541(new{kind="service541",section,refresh,city=section=="weather"?journal.briefCity:""});}
 void LoadBrief541(bool force){
  if(Option("Weather"))Fetch541("weather",force);
  if(Option("News"))Fetch541("news",force);
  if(Option("JEE preparation"))Fetch541("study");
  if(Option("Calendar")){SendSchedule("list");if(!String.IsNullOrWhiteSpace(journal.calendarFile))ReadCalendar541(journal.calendarFile);}
  Fetch541("usage");
 }
 bool Intelligence541Event(string k,Dict d){
  if(k=="ready"&&!checking){
   Later(1500,()=>{
    if(!ready||closing)return;
    if(!inTray)LoadBrief541(false);
    if(!startedBrief&&!full54&&!inTray&&Option("Startup briefing")&&!Silent541()){
     startedBrief=true;
     ShowAuroraNotification("briefing",DateTime.Now.ToString("dddd, dd MMM"),Cap60((Option("JEE preparation")?Plan541():"")+"   "+(Option("System health")?Health541():""),105));
    }
    if(!startedBrief&&full54&&Option("Startup briefing")&&!hidden54&&sheet.Visibility!=Visibility.Visible){
     startedBrief=true;Request541(new{kind="briefed541"});Brief541(false);
     if(Option("Auto narration",false)&&!Silent541()&&(!Option("Morning narration only")||DateTime.Now.Hour<12)){
      autoRead=true;Later(6500,()=>{if(autoRead&&page541=="brief"&&full54&&state=="idle"&&!Silent541())ReadBrief541();autoRead=false;});
     }
    }
   });
  }
  if(k=="step541"){
   var item=auroraTaskItems.LastOrDefault();if(item!=null)item[0]=True(d,"ok")?"done":"failed";
   Log541(True(d,"ok")?"Tool returned":"Tool reported failure");return true;
  }
  if(k=="telemetry"){
   if(d.ContainsKey("free"))disk541=Val(d,"free")+" GB free of "+Val(d,"capacity")+" GB";
   if(d.ContainsKey("adapter"))net541=True(d,"adapter")?"Network adapter up":"Adapters offline";
  }
  if(k=="panel541"){
   string name=Val(d,"section");reports[name]=d;
   if(name=="microphone"&&d.ContainsKey("error"))Log541("Microphone check unavailable");
   if(!full54||sheet.Visibility!=Visibility.Visible)return true;
   if(page541=="brief")Brief541(evening541);
   else if(page541=="study"&&name=="study")StudyPlan541(false);
   else if(page541=="memory"&&name=="memory")Memory541(false);
   return true;
  }
  if(k=="schedule"&&full54&&page541=="brief")Later(100,()=>{if(page541=="brief")Brief541(evening541);});
  return false;
 }
 string Countdown541(){
  foreach(int n in new[]{120,121,122,123,124,128,402,403,404,405,406,407}){
   var day=new DateTime(2027,n/100,n%100);
   if(day>=DateTime.Today)return (day-DateTime.Today).Days+" days   ·   "+day.ToString("dd MMM yyyy")+"\nNext published exam day, not your slot";
  }
  return "No upcoming 2027 exam date on file";
 }
 string Greeting541(){
  var n=DateTime.Now;int lang=(int)Opt54("Language",0);
  var date=n.ToString("dddd, dd MMMM");
  if(lang==1)return (n.Hour<12?"सुप्रभात":n.Hour<17?"नमस्कार":"शुभ संध्या")+"। आज "+n.ToString("dddd, dd MMMM",new System.Globalization.CultureInfo("hi-IN"))+" है।";
  if(lang==2)return "Namaste. Aaj "+date+" hai. Aapka briefing taiyaar hai.";
  return "Good "+(n.Hour<12?"morning":n.Hour<17?"afternoon":"evening")+". It's "+date+".";
 }
 string Weather541(){
  var d=Data541("weather");if(d.ContainsKey("error"))return Val(d,"error");
  if(!d.ContainsKey("now"))return "Forecast pending";
  var now=(Dict)d["now"];string u="°"+Val(d,"units");
  return Val(d,"location")+"   ·   "+Val(now,"temp")+u+"   ·   "+Val(now,"sky")+"\nFeels like "+Val(now,"feels_like")+u+
   String.Join("",Rows541(d,"days").Select(x=>"\n"+Val(x,"date")+"    "+Val(x,"low")+"–"+Val(x,"high")+u+"    Rain "+(Val(x,"rain_chance")==""?"—":Val(x,"rain_chance")+"%")))+(Val(d,"aqi")==""?"":"\nUS AQI   "+Val(d,"aqi"));
 }
 string Agenda541(bool tomorrow){
  string key=DateTime.Today.AddDays(tomorrow?1:0).ToString("yyyy-MM-dd");
  var items=Upcoming541().Where(x=>Val(x,"stamp").StartsWith(key)).Select(x=>Val(x,"clock")+"   "+Val(x,"label")).Concat(Rows541(Data541("study"),"pending_tasks").Where(x=>Val(x,"due_date")==key).Select(x=>Val(x,"subject")+"   /   "+Val(x,"chapter"))).ToList();
  return items.Count==0?"No saved entries for this day":String.Join("\n",items.Take(8));
 }
 string Plan541(){
  var d=Data541("study");if(d.ContainsKey("error"))return Val(d,"error");
  var mock=Rows541(d,"recent_mocks").LastOrDefault();string weak=Values541(d,"weak_chapters");
  return (int)(journal.today/60)+" / "+journal.target+" minutes today   ·   "+journal.completed+" sessions"+
    (mock==null?"":"\nLast mock   "+Val(mock,"name")+"   "+Val(mock,"score")+" / "+Val(mock,"max_score"))+(weak==""?"":"\nReview first   "+weak);
 }
 TextBlock liveHealth541;
 string Health541(){
  return (ready&&(DateTime.UtcNow-sampleTime54).TotalSeconds<9?String.Join("    ",numbers54.Select((v,i)=>new[]{"CPU ","GPU ","RAM ","Battery "}[i]+v.Text)):"No recent sample")+"\n"+disk541+"   ·   "+net541;
 }
 void ReadBrief541(){
  int lang=(int)Opt54("Language",0);
  string study=lang==1?"आज आपने "+(int)(journal.today/60)+" मिनट पढ़ाई की है।":lang==2?"Aaj aapne "+(int)(journal.today/60)+" minutes study ki hai.":Plan541();
  string agenda=Agenda541(evening541);
  if(agenda.StartsWith("No saved"))agenda=lang==1?"कोई कार्यक्रम दर्ज नहीं है।":lang==2?"Koi schedule save nahi hai.":agenda;
  string text=Greeting541()+(Option("JEE preparation")?" "+study:"")+(Option("Calendar")?" "+agenda:"")+(Option("Weather")&&Data541("weather").ContainsKey("now")?" "+Weather541():"");
  Request541(new{kind="service541",section="speak",text});
 }
 void Link541(Panel p,string title,string url){
  Uri u;if(!Uri.TryCreate(url,UriKind.Absolute,out u)||u.Scheme!="https"||u.UserInfo!="")return;
  var b=Btn54(p,"",()=>{try{Process.Start(u.AbsoluteUri);}catch{Notify("Could not open link");}});
  b.Content=new TextBlock{Text=title,Width=440,TextWrapping=TextWrapping.Wrap};
 }
 void Brief541(bool evening){
  evening541=evening;var p=Sheet54(evening?"Evening intelligence":"Daily intelligence");page541="brief";
  Label54(p,ready?"●   SYSTEM ONLINE":"○   ENGINE OFFLINE",14,ready?"#22E6A1":Amber);
  Label54(p,Greeting541(),22,White54);
  var row=Row54(p);Btn54(row,"Read aloud",ReadBrief541);Btn54(row,"Refresh",()=>LoadBrief541(true));Btn54(row,"Skip",()=>Layout54("Command"));
  int detail=(int)Opt54("Detail",1);
  if(Option("JEE preparation")){
   Label54(p,"JEE MAIN   /   2027",15,Amber);Label54(p,Countdown541(),18,White54);Label54(p,Plan541());
   if(detail>0)foreach(var task in Rows541(Data541("study"),"pending_tasks").OrderBy(t=>Val(t,"due_date")).Take(detail==2?10:3))Label54(p,Val(task,"due_date")+"    "+Val(task,"subject")+"    "+Val(task,"chapter"));
   Btn54(p,"Edit revision plan  ›",()=>StudyPlan541(true));
  }
  if(Option("Calendar")){
   Btn54(p,"Calendar   /   "+calendarStatus,Calendar541);
   Label54(p,evening?"TOMORROW   /   LOCAL":"TODAY   /   LOCAL",15,Ice);Label54(p,Agenda541(evening),17,White54);
   if(evening){
    var first=Upcoming541().FirstOrDefault(x=>Val(x,"stamp").StartsWith(DateTime.Today.AddDays(1).ToString("yyyy-MM-dd")));
    DateTime at;if(first!=null&&DateTime.TryParse(Val(first,"stamp"),out at)&&at.Hour>=5&&at.Hour<12)Label54(p,"Suggested wake time   "+at.AddMinutes(-60).ToString("HH:mm")+"   ·   one hour before first entry");
   }
   if(detail>0)foreach(var x in Upcoming541().Take(5))Btn54(p,Val(x,"when")+"   "+Short(Val(x,"label")),()=>{var q=Sheet54("Schedule detail");Label54(q,Val(x,"when")+"\n"+Val(x,"label"),19,White54);Btn54(q,"Back to briefing",()=>Brief541(evening));});
  }
  if(Option("Weather")){Label54(p,"WEATHER   /   OPEN-METEO",15,Ice);Label54(p,Weather541());}
  if(Option("System health")){Label54(p,"SYSTEM HEALTH",15,Ice);liveHealth541=Label54(p,Health541());}
  if(Option("Music")&&mediaAppName=="Apple Music"&&track!=""){Label54(p,track+"   /   "+artist);if(!playing)Btn54(p,"Resume Apple Music",()=>Post("music","","play"));}
  if(Option("News")){
   Label54(p,"NEWS   /   GOOGLE NEWS INDIA",15,Ice);var d=Data541("news");
   if(!d.ContainsKey("rows"))Label54(p,d.ContainsKey("error")?Val(d,"error"):"Retrieving headlines…");
   foreach(var x in Rows541(d,"rows").Take(detail==0?1:detail==1?3:5)){
    Link541(p,Val(x,"title"),Val(x,"link"));Label54(p,Val(x,"source")+"   ·   "+Val(x,"pubDate"),13);
   }
  }
 }
 bool Silent541(){
  int h=DateTime.Now.Hour,a=(int)Opt54("Quiet from",22),b=(int)Opt54("Quiet until",7);
  return dndEnabled||quiet||(a>b?h>=a||h<b:h>=a&&h<b);
 }
 void Suggest541(){
  var now=DateTime.Now;
  if((now-lastBriefCheck).TotalSeconds<20||!ready||checking||hidden54)return;
  lastBriefCheck=now;
  if(Silent541()||state!="idle")return;
  double day=now.Date.Ticks/TimeSpan.TicksPerDay;
  if(Option("Evening summary",false)&&now.Hour==(int)Opt54("Evening hour",19)&&Opt54("lastEvening",0)!=day&&full54&&sheet.Visibility!=Visibility.Visible){
   opts["lastEvening"]=day;Save54();LoadBrief541(false);Brief541(true);return;
  }
  if(!Option("Suggestions")||now<lastTip541.AddMinutes(15))return;
  string tip="";
  if(telBatPct>=0&&telBatPct<18&&!telBatPlug&&(DateTime.UtcNow-sampleTime54).TotalSeconds<10)tip="Battery low   ·   "+telBatPct+"%";
  else{
   foreach(var x in Upcoming541()){
    DateTime at;if(DateTime.TryParse(Val(x,"stamp"),out at)&&at>now&&at<=now.AddMinutes(15)){tip=Val(x,"clock")+"   "+Val(x,"label");break;}
   }
   if(tip==""&&Option("JEE preparation")){var task=Rows541(Data541("study"),"pending_tasks").FirstOrDefault(x=>Val(x,"due_date")==now.ToString("yyyy-MM-dd"));if(task!=null)tip="Due today   ·   "+Val(task,"chapter");}
  }
  if(tip!=""&&tip!=nextAlert){lastTip541=now;nextAlert=tip;Notify(tip);}
 }
 DateTime lastTip541;
}

