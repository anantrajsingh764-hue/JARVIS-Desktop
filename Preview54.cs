using System;
using System.Linq;
using System.IO;
using System.Diagnostics;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 static int PreviewMain54(string[] args){
  var clock=Stopwatch.StartNew();
  try{
   var app=new Application();
   dir=System.IO.Path.GetFullPath("screenshots54");Directory.CreateDirectory(dir);
   pref=System.IO.Path.Combine(dir,"unused.json");auroraPrefPath=pref;
   var w=new JarvisOrb(args.Contains("endurance")?Environment.CurrentDirectory:dir);app.MainWindow=w;if(args.Contains("endurance")){w.Endurance541(app,clock,int.Parse(args[2]));return (w.acks61>0||File.Exists("memory611.flag"))&&File.ReadAllText("endurance.log").Contains("PASS")?0:6;}if(args.Contains("bench")){w.Bench54(app,clock);return 0;}w.Preview54(clock,args.Length>1);
   return 0;
  }catch(Exception ex){File.WriteAllText("preview-error.txt",ex.ToString());return 4;}
 }
 BitmapSource Snapshot54(int width){
  board.Measure(new Size(board.Width,board.Height));board.Arrange(new Rect(0,0,board.Width,board.Height));board.UpdateLayout();
  var bitmap=new RenderTargetBitmap(width,(int)Math.Round(width*board.Height/board.Width),96*width/board.Width,96*width/board.Width,PixelFormats.Pbgra32);
  bitmap.Render(board);return bitmap;
 }
 void Shot54(string name,int width=1920,double intro=1){
  if(telCpu>=0)sampleTime54=DateTime.UtcNow;
  Refresh54();UpdateCards541();Paint54(.1,EffectiveVisualState(),intro,false);
  var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(Snapshot54(width)));
  using(var f=File.Create(System.IO.Path.Combine(dir,name+".png")))enc.Save(f);
 }
 void Preview54(Stopwatch clock,bool movie){
  preview54=true;health541="Isolated preview";auroraEnabled=true;InitAuroraWindows();Build54();full54=true;ready=true;voice="ready";mic=true;
  opts["Reduced motion"]=0;
  var calendar=ParseCalendar541("BEGIN:VEVENT\r\nDTSTART:20270114T110000\r\nSUMMARY:Practice\r\nEND:VEVENT");
  AssertUI(calendar.Count==1&&Val(calendar[0],"clock")=="11:00","Calendar local time");
  if(File.Exists("capture541.json"))foreach(var sample in js.Deserialize<Dict[]>(File.ReadAllText("capture541.json")))Receive(sample);
  Shot54("01-idle");
  string report="Offscreen startup including first PNG "+clock.ElapsedMilliseconds+" ms, tier "+(RenderCapability.Tier>>16)+"\n";
  state="listening";sttPartial="Jarvis, let’s revise rotational motion.";
  for(int i=0;i<32;i++)latestAudioBands[i]=(float)(.4+.28*Math.Sin(i*1.75));
  hasLatestBands=true;latestBandsAt=DateTime.UtcNow;level=.65;Shot54("02-listening");
  history.Add(new[]{"You",sttPartial});sttPartial="";state="thinking";Shot54("03-thinking");
  state="speaking";history.Add(new[]{"Jarvis","Let’s start with torque. What happens when you double the lever arm?"});latestBandsAt=DateTime.UtcNow;Shot54("04-speaking");
  state="executing";phase541="Executing";activeTask="Review a study playlist";RecordAuroraToolStep("open_url","YouTube");Shot54("05-executing");
  state="idle";phase541="";track="Nightfall";artist="Preview session";playing=true;mediaAppName="Apple Music";mediaPosS=74;mediaDurS=191;SetAuroraAlbumArt(Convert.ToBase64String(MakeSyntheticAlbumPng()));latestBandsAt=DateTime.UtcNow;Shot54("06-music");
  SetMediaArtwork(Convert.ToBase64String(MakeSyntheticAlbumPng()));
  Layout54("Music");Shot54("32-music-studio",1536);AssertUI(studios.IsVisible||studios.Visibility==Visibility.Visible,"music studio");
  Layout54("Lighting");Shot54("33-lighting-studio",1536);
  if(Environment.GetCommandLineArgs().Contains("studios")){
   foreach(var pair in floating){
    var view=(FrameworkElement)pair.Value.Content;
    var size=new Size(400,740);
    view.Measure(size);view.Arrange(new Rect(size));view.UpdateLayout();
    var image=new RenderTargetBitmap(400,740,96,96,PixelFormats.Pbgra32);
    var background=new DrawingVisual();
    using(var dc=background.RenderOpen())dc.DrawRectangle(ColorOf("#081323"),null,new Rect(size));
    image.Render(background);image.Render(view);
    var encoder=new PngBitmapEncoder();encoder.Frames.Add(BitmapFrame.Create(image));
    using(var stream=File.Create(System.IO.Path.Combine(dir,"mini-"+pair.Key+".png")))encoder.Save(stream);
   }
   Layout54("Music");Layout54("Command");
   AssertUI(coreBox54.Child==core&&body.Visibility==Visibility.Visible,"restore dashboard after studios");
   ShutdownAurora();return;
  }
  Layout54("Command");AssertUI(body.Visibility==Visibility.Visible,"return to dashboard");
  playing=false;track="";journal.chapter="Rotational motion";SyncStudy54();Layout54("Focus");Shot54("07-focus");
  Layout54("Conversation");Shot54("08-conversation");Layout54("Ambient");Shot54("09-ambient");Settings541();Shot54("10-settings");Widgets54();Shot54("11-widgets");
  Calendar541();Shot54("21-calendar");Brief541(false);Shot54("15-briefing");StudyPlan541(false);Shot54("16-study");Diagnostics541();Shot54("17-diagnostics");BriefOptions541();Shot54("18-options");Memory541(false);Shot54("19-memory");Brief541(true);Shot54("20-evening");
  cortexData60=new Dict{
   {"stage","VERIFICATION"},
   {"last_decision",new Dict{{"level","L3"},{"label","Planning"},{"reason","Resolved target against active YouTube search context"},{"local_preferred",true}}},
   {"world",new Dict{
    {"active_application","youtube"},{"active_title","JEE Physics Rotational Motion — YouTube"},
    {"active_source","winapi.foreground"},{"active_confidence",0.95},{"freshness_s",1.2},
    {"current_activity",new Dict{{"type","studying"},{"subject","Physics"},{"topic","Rotational Motion"},{"classification","inference"},{"confidence",0.78},{"source","heuristic"}}},
    {"conversation",new Dict{{"referenced_application","youtube"},{"last_search_query","JEE rotational motion one shot"}}},
    {"media",new Dict{{"application","Apple Music"},{"state","paused"},{"title","Nightfall"}}},
    {"study",new Dict{{"session_active",true},{"subject","Physics"},{"today_minutes",95},{"daily_goal_minutes",360}}}
   }},
   {"observation_history",new object[]{new Dict{{"channel","foreground"},{"source","winapi.foreground"},{"summary","youtube: JEE Physics Rotational Motion"}}}},
   {"plan",new Dict{{"recent",new object[]{new Dict{{"level","L1"},{"state","COMPLETED"},{"goal","Play the second one (resolved to YouTube result #2)"}}}}}},
   {"reflections",new object[]{new Dict{{"task_name","activate_apple_music"},{"outcome","success"},{"result_verified",true},{"lesson","Verified winapi.activate_and_verify resolved background focus cleanly."}}}},
   {"memory",new Dict{
    {"counts",new Dict{{"enabled",true},{"working",4},{"episodic",18},{"semantic",7},{"procedural",3},{"prospective",2}}},
    {"semantic",new object[]{new Dict{{"id",1},{"category","preference"},{"provenance","explicit_user"},{"fact_text","Prefer concise Physics derivation explanations"}}}},
    {"procedural",new object[]{new Dict{{"task_name","activate_apple_music"},{"success_count",4},{"confidence",0.92}}}},
    {"prospective",new object[]{new Dict{{"kind","task"},{"title","Complete 30 Electrostatics PYQs"}}}}
   }},
   {"goals",new object[]{new Dict{{"id","jee180"},{"title","Reach 180 marks in JEE Main"},{"status","active"},{"progress_pct",82.0},{"deadline","2027-01-20"},{"next_action","Close 32-mark gap via Rotational Motion PYQs"}}}},
   {"diagnostics",new Dict{{"total",28},{"local_pct",78.6},{"success_rate",96.4},{"verification_rate",92.9},{"context_resolution_failures",0},{"by_level",new Dict{{"L0",14},{"L1",8},{"L2",3},{"L3",2},{"L4",1},{"L5",0}}}}},
   {"capabilities",new Dict{
    {"apple_music",new Dict{{"label","Apple Music control"},{"status","available"},{"detail","SMTC + foreground-guarded UI"}}},
    {"screen_inspection",new Dict{{"label","Screen inspection"},{"status","available"},{"detail","Authorized UI Automation & on-demand OCR"}}},
    {"cloud_calendar",new Dict{{"label","Cloud calendar"},{"status","not_connected"},{"detail","No live cloud account linked"}}}
   }},
   {"permissions",new Dict{{"screen_inspection",true},{"desktop_automation",true}}},
   {"emergency_stopped",false},
   {"excluded_apps",new object[]{"keepassxc.exe"}},
   {"proactive",new Dict{{"enabled",true},{"quiet_hours","23:00-07:00"},{"active_suggestions",new object[]{new Dict{{"id","s1"},{"delivery_mode","DASHBOARD_SUGGESTION"},{"title","Suggested revision: Rotational Motion"}}}}}},
   {"knowledge",new object[]{new Dict{{"id","k1"},{"title","HC Verma Ch.10 Notes.pdf"},{"chunk_count",14}}}},
   {"audit",new object[]{new Dict{{"allowed",true},{"action","open_app"},{"risk","safe_local"},{"reason","Authorized"}}}}
  };
  Palette61();Shot54("30-command-palette");
  Cortex60("api",false);Shot54("29-usage-empty");
  Cortex60("world",false);Shot54("23-cortex-world");
  Cortex60("activity",false);Shot54("24-cortex-activity");
  Cortex60("memory",false);Shot54("25-cortex-memory");
  Cortex60("goals",false);Shot54("26-cortex-goals");
  Cortex60("diagnostics",false);Shot54("28-cortex-diagnostics");
  Cortex60("privacy",false);Shot54("27-cortex-privacy");
  cortexData60["usage61"]=new Dict{
   {"attempts",42},{"success",40},{"input",128400},{"output",18200},{"cached",24000},{"thinking",1900},{"tool",6400},{"estimated",2},{"retries",2},{"fallback",3},{"pending",0},{"commands",68},{"cloud",24},{"latency",412},{"errors",""},{"last","gemini / gemini-3.1-flash-lite"},{"priced",false},{"cost",0},{"rpm_current",3},{"tpm_current",14200},{"cache_hits",9},{"dedup_hits",4},{"queue_len",0},{"active_concurrent",0},{"max_concurrent",1},{"rate_status","Ready"},{"recovery_s",0},
   {"available","gemini / gemini-3.1-flash-lite"},
   {"quota_note","Local ledger & configured safe ceilings (live Google studio balance not queried by API)"},
   {"policy",new Dict{{"mode","Balanced"},{"session",450},{"hour",150},{"day",450},{"max_concurrent",1},{"context",16000},{"tokens",20000},{"actions",8},{"alert",80},{"provider","configured"},{"model",""},{"input_rate",0},{"output_rate",0},{"dollars",0},{"fallback",true},{"background",false},{"personal",false},{"vision",false}}},
   {"used",new Dict{{"session",42},{"hour",14},{"day",42}}},
   {"left",new Dict{{"session",408},{"hour",136},{"day",408}}},
   {"providers",new Dict{{"gemini",42}}},
   {"models",new Dict{
    {"gemini-3.1-flash-lite",new Dict{{"tier",1},{"safe_rpm",12},{"safe_rpd",450},{"tpm_limit",250000},{"used_today",38},{"remaining_rpd_est",412},{"rpm_60s",3},{"tpm_60s",14200},{"circuit","CLOSED"},{"cooldown_s",0}}},
    {"gemini-3.8-flash",new Dict{{"tier",2},{"safe_rpm",4},{"safe_rpd",18},{"tpm_limit",250000},{"used_today",2},{"remaining_rpd_est",16},{"rpm_60s",0},{"tpm_60s",0},{"circuit","CLOSED"},{"cooldown_s",0}}},
    {"gemini-3.6-flash",new Dict{{"tier",3},{"safe_rpm",4},{"safe_rpd",18},{"tpm_limit",250000},{"used_today",2},{"remaining_rpd_est",16},{"rpm_60s",0},{"tpm_60s",0},{"circuit","CLOSED"},{"cooldown_s",0}}},
    {"gemini-helium",new Dict{{"tier",3},{"safe_rpm",4},{"safe_rpd",18},{"tpm_limit",250000},{"used_today",0},{"remaining_rpd_est",18},{"rpm_60s",0},{"tpm_60s",0},{"circuit","CLOSED"},{"cooldown_s",0}}}
   }}
  };
  Cortex60("api",false);Shot54("31-cortex-api-62");
  Layout54("Command");for(int i=0;i<20;i++)core.Frame(.067,"idle",null,0,false,1);Shot54("12-lower",1366);Shot54("13-enter",1920,.56);
  full54=false;auroraMode="expanded";StepAuroraFrames("idle",0.05,false);
  CaptureAuroraWindow(auroraPanelWin,auroraRoot,System.IO.Path.Combine(dir,"22-aurora.png"),"dark");
  auroraMode="compact";StepAuroraFrames("idle",0,true);
  CaptureAuroraWindow(auroraCompactWin,(FrameworkElement)auroraCompactWin.Content,System.IO.Path.Combine(dir,"14-compact.png"),"dark");
  auroraPanelWin.Hide();auroraCompactWin.Hide();
  full54=true;
  if(movie){
   for(int i=0;i<90;i++){
    state=i<30?"idle":i<55?"listening":i<70?"thinking":"speaking";
    if(i==58)Layout54("Conversation");
    level=.5+.4*Math.Sin(i);for(int j=0;j<32;j++)latestAudioBands[j]=(float)(level*(.5+.45*Math.Sin(i*.4+j)));
    latestBandsAt=DateTime.UtcNow;Shot54("frame"+i.ToString("000"),960,Math.Min(1,i/20.0));
   }
  }
  Layout54("Command");
  foreach(string modeName in new[]{"idle","listening"}){
   var proc=Process.GetCurrentProcess();var cpu=proc.TotalProcessorTime;clock.Restart();
   for(int i=0;i<24;i++){latestBandsAt=DateTime.UtcNow;Paint54(.04,modeName,1,false);Snapshot54(1920);}
   double sec=clock.Elapsed.TotalSeconds;proc.Refresh();
   report+=String.Format("{0} {1:F1} fps {2:F1} ms/frame CPU {3:F2}% working set {4:F1} MiB\n",modeName,24/sec,sec*1000/24,(proc.TotalProcessorTime-cpu).TotalSeconds/sec/Environment.ProcessorCount*100,proc.WorkingSet64/1048576.0);
  }
  File.WriteAllText(System.IO.Path.Combine(dir,"metrics.txt"),report);
  var now=DateTime.UtcNow;var journalTest=new Journal54{since=now.Ticks,minutes=1};
  journalTest.Update(now.AddSeconds(15));journalTest.since=0;journalTest.Update(now.AddMinutes(8));
  if(journalTest.elapsed!=15)throw new Exception("Pause");
  journalTest.since=now.AddMinutes(8).Ticks;journalTest=js.Deserialize<Journal54>(js.Serialize(journalTest));journalTest.Update(now.AddHours(1));
  if(journalTest.elapsed!=60||journalTest.completed!=1)throw new Exception("Resume");
  var midnight=DateTime.Today.ToUniversalTime();journalTest=new Journal54{since=midnight.AddMinutes(-2).Ticks,minutes=1};journalTest.Update(midnight.AddMinutes(2));
  AssertUI(journalTest.today==0&&journalTest.completed==0,"midnight cutoff");
  Expand54(0);Layout54("Command");Expand54(4);Layout54("Focus");Layout54("Command");
  ShutdownAurora();
 }
}

