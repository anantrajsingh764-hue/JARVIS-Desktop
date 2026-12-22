using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 Dict cortexData60=new Dict();
 string cortexTab60="world",cortexStage60="IDLE",cortexLevel60="",cortexSearch60="";
 bool Cortex60Event(string k,Dict d){
  if(k=="confirm_pref61"){
   Show61("memory");string rid=Val(d,"rid");
   SendCortex60("preview_delete",new Dict{{"id",rid}});return true;
  }
  if(k=="cortex60"){
   if(Val(d,"confirm61")!=""&&Confirm541("Forget this preference?\n"+Val(d,"confirm61"))){SendCortex60("memory_delete",new Dict{{"id",Val(d,"rid")}});return true;}
   cortexData60=d;
   string msg=Val(d,"message");
   if(msg!=""&&!checking&&!preview54)Notify(msg);
   if(full54&&sheet!=null&&sheet.Visibility==Visibility.Visible&&page541=="cortex")
    Cortex60(cortexTab60,false);
   return true;
  }
  if(k=="cortex_stage"){
   cortexStage60=Val(d,"stage");cortexLevel60=Val(d,"level");
   Log541("CORTEX "+(cortexLevel60==""?"":cortexLevel60+" ")+cortexStage60);
   if(full54&&sheet!=null&&sheet.Visibility==Visibility.Visible&&page541=="cortex"&&cortexTab60=="activity")
    Cortex60("activity",false);
   return true;
  }
  if(k=="cortex_suggestion"){
   string ttl=Val(d,"title"),dm=Val(d,"delivery_mode");
   if(ttl!=""){
    Log541("Proactive: "+ttl);
    if(!checking&&!preview54&&!Silent541()&&dm!="SILENT"&&dm!="DASHBOARD_SUGGESTION")Notify(ttl);
   }
   return true;
  }
  return false;
 }
 void SendCortex60(string action,Dict extra=null){
  if((checking||preview54)&&!soak61)return;
  if(!ready){Notify("Waiting for Mark II / CORTEX runtime");return;}
  var payload=new Dict{{"kind","cortex60"},{"action",action},{"tab",cortexTab60},{"query",cortexSearch60}};
  if(extra!=null)foreach(var kv in extra)payload[kv.Key]=kv.Value;
  try{Write(js.Serialize(payload));}catch{Notify("CORTEX backend unavailable");}
 }
 static Dict SubDict60(Dict d,string key){
  if(d!=null&&d.ContainsKey(key)&&d[key] is Dict)return (Dict)d[key];
  return new Dict();
 }
 static string Cap60(string text,int max=180){
  string s=(text??"").Replace("\r"," ").Replace("\n"," ").Trim();
  return s.Length>max?s.Substring(0,max-3)+"...":s;
 }
 void Cortex60(string tab,bool fetch){
  cortexTab60=String.IsNullOrEmpty(tab)?"world":tab;

  if(sheet!=null)sheet.Width=720;
  var p=Sheet54("FUSION 6.5.1   /   INTELLIGENCE CENTRE");
  page541="cortex";
  // Navigation tabs row
  var tabs=Row54(p);tabs.Margin=Gap(0,4);
  string[][] tabDefs={
   new[]{"world","World"},new[]{"activity","Activity"},new[]{"memory","Memory"},
   new[]{"goals","Goals"},new[]{"diagnostics","Diagnostics"},new[]{"privacy","Privacy"},new[]{"api","API usage"}
  };
  foreach(var td in tabDefs){
   string tk=td[0];bool active=cortexTab60==tk;
   var b=Btn54(tabs,td[1],()=>Cortex60(tk,true));
   b.Padding=Gap(10,6);b.FontSize=13.5;
   if(active){b.Background=ColorOf("#154D69");b.Foreground=ColorOf(White54);b.BorderBrush=ColorOf(Ice);}
  }
  Mount(p,new Border{Height=1,Margin=Gap(2,6),Background=ColorOf("#244A5C")});
  var w=SubDict60(cortexData60,"world");
  if(w.Count==0&&!fetch&&!preview54){Label54(p,"Synchronizing with CORTEX engine...",16,Ice);}
  if(cortexTab60=="api")Usage61(p);
  else if(cortexTab60=="world")RenderCortexWorld60(p,w);
  else if(cortexTab60=="activity")RenderCortexActivity60(p);
  else if(cortexTab60=="memory")RenderCortexMemory60(p);
  else if(cortexTab60=="goals")RenderCortexGoals60(p);
  else if(cortexTab60=="diagnostics")RenderCortexDiagnostics60(p);
  else if(cortexTab60=="privacy")RenderCortexPrivacy60(p);
  if(fetch&&(soak61||(!preview54&&!checking)))SendCortex60("snapshot");
 }
 void RenderCortexWorld60(Panel p,Dict w){
  Label54(p,"ENVIRONMENT & FOREGROUND STATE",14,Amber);
  string app=Val(w,"active_application"),ttl=Val(w,"active_title"),src=Val(w,"active_source"),age=Val(w,"freshness_s"),conf=Val(w,"active_confidence");
  Label54(p,"Active application   "+(app==""?"Desktop / unknown":app)+(ttl==""?"":"   ·   "+Cap60(ttl,95))+"\nSource   "+(src==""?"pending":src)+"   ·   Confidence "+(conf==""?"—":conf)+"   ·   Age "+(age==""?"—":age+" s"),16,White54);
  var prev=Rows541(w,"recent_applications").Reverse().FirstOrDefault(x=>Val(x,"app")!=app);
  if(prev!=null)Label54(p,"Previous    /    "+Val(prev,"app"),15,Ice);
  var act=SubDict60(w,"current_activity");
  string cls=Val(act,"classification");
  string tag=cls=="observed"?"OBSERVED":cls=="inference"?"INFERRED":"UNKNOWN";
  Label54(p,"CURRENT ACTIVITY  ["+tag+"]",14,Ice);
  Label54(p,Val(act,"type")+(Val(act,"subject")==""?"":"   ·   "+Val(act,"subject"))+(Val(act,"topic")==""?"":"   ·   "+Val(act,"topic"))+"\nConfidence "+Val(act,"confidence")+"   ·   Source "+Val(act,"source"),16,White54);
  var conv=SubDict60(w,"conversation");
  var med=SubDict60(w,"media");
  var st=SubDict60(w,"study");
  Label54(p,"ACTIVE SIGNALS",14,Ice);
  Label54(p,"Conversation topic   "+(Val(conv,"referenced_application")==""?"none":Val(conv,"referenced_application"))+(Val(conv,"last_search_query")==""?"":"   /   search '"+Val(conv,"last_search_query")+"'")
   +"\nMedia   "+(Val(med,"application")==""?"Apple Music":Val(med,"application"))+" ("+Val(med,"state")+")"+(Val(med,"title")==""?"":"   ·   "+Val(med,"title"))
   +"\nStudy session   "+(True(st,"session_active")?"Active ("+Val(st,"subject")+")":"Inactive")+"   ·   Today "+Val(st,"today_minutes")+"/"+Val(st,"daily_goal_minutes")+" min",15,Soft);
  Label54(p,"RECENT OBSERVATIONS",14,Ice);
  var obs=Rows541(cortexData60,"observation_history").Reverse().Take(6).ToList();
  if(obs.Count==0)Label54(p,"No recent non-private observations logged.",14);
  foreach(var o in obs)Label54(p,Val(o,"channel")+"   ["+Val(o,"source")+"]   "+Cap60(Val(o,"summary"),110),14,Soft);
  Btn54(p,"Refresh world snapshot",()=>SendCortex60("snapshot"));
 }
 void RenderCortexActivity60(Panel p){
  Timeline61(p);
  Label54(p,"COGNITIVE PIPELINE STAGE",14,Amber);
  string stg=Val(cortexData60,"stage");if(stg=="")stg=cortexStage60;
  var dec=SubDict60(cortexData60,"last_decision");
  string lvl=Val(dec,"level")!=""?Val(dec,"level"):cortexLevel60;
  Label54(p,"Stage   "+(stg==""?"IDLE":stg)+(lvl==""?"":"   ·   Reasoning "+lvl+" ("+Val(dec,"label")+")"),18,White54);
  if(Val(dec,"reason")!="")Label54(p,"Routing   "+Val(dec,"reason")+"   [local="+(True(dec,"local_preferred")?"yes":"ai")+"]",14.5,Ice);
  Label54(p,"EXECUTION LIFECYCLE",14,Ice);
  var plan=SubDict60(cortexData60,"plan");
  var recPlans=Rows541(plan,"recent").Reverse().Take(4).ToList();
  if(recPlans.Count==0)Label54(p,"Pipeline tracks RECEIVED -> CONTEXT -> PLAN -> VALIDATE -> EXEC -> VERIFY -> REFLECT -> COMPLETED.",14.5,Soft);
  foreach(var pl in recPlans)Label54(p,"["+Val(pl,"level")+"] "+Val(pl,"state")+"   ·   "+Cap60(Val(pl,"goal"),95),15,White54);
  Label54(p,"STRUCTURED REFLECTIONS & ADAPTIVE LEARNING",14,Ice);
  var refs=Rows541(cortexData60,"reflections").Take(5).ToList();
  if(refs.Count==0)Label54(p,"Verified execution outcomes and recovery lessons appear here.",14.5,Soft);
  foreach(var rf in refs){
   string line=Val(rf,"task_name")+" -> "+Val(rf,"outcome")+(True(rf,"result_verified")?" [verified]":" [unverified]");
   if(Val(rf,"lesson")!="")line+="\n  Lesson: "+Cap60(Val(rf,"lesson"),120);
   Label54(p,line,14,White54);
  }
 }
 void RenderCortexMemory60(Panel p){
  var mem=SubDict60(cortexData60,"memory");
  var cnt=SubDict60(mem,"counts");
  bool enabled=cnt.Count==0||True(cnt,"enabled");
  Label54(p,"FIVE-TIER MEMORY STORE",14,Amber);
  Label54(p,"Working "+Val(cnt,"working")+"   ·   Episodic "+Val(cnt,"episodic")+"   ·   Semantic "+Val(cnt,"semantic")+"   ·   Procedural "+Val(cnt,"procedural")+"   ·   Prospective "+Val(cnt,"prospective"),15,Ice);
  var searchRow=Row54(p);
  var qBox=Field54(searchRow,"Search memory");qBox.Width=250;qBox.Text=cortexSearch60;
  Btn54(searchRow,"Search",()=>{cortexSearch60=qBox.Text.Trim();SendCortex60("snapshot");});
  Btn54(searchRow,"Consolidate",()=>SendCortex60("consolidate"));
  Btn54(searchRow,enabled?"Disable":"Enable",()=>SendCortex60("memory_enable",new Dict{{"enabled",!enabled}}));
  var addRow=Row54(p);
  var addBox=Field54(addRow,"Add preference or fact");addBox.Width=360;
  Btn54(addRow,"Remember",()=>{string t=addBox.Text.Trim();if(t!="")SendCortex60("memory_add",new Dict{{"text",t},{"category","fact"}});});
  Label54(p,"SEMANTIC MEMORY (EDITABLE / SENSITIVE FILTERED)",14,Ice);
  var semRows=Rows541(mem,"semantic").Take(8).ToList();
  if(semRows.Count==0)Label54(p,"No matching semantic memories.",14.5);
  foreach(var item in semRows){
   string rid=Val(item,"id"),ft=Val(item,"fact_text"),prov=Val(item,"provenance");
   Label54(p,prov+"   /   "+Val(item,"source")+"   ·   "+Val(item,"category")+"    "+Num61(item,"confidence").ToString("P0"),13,Ice);
   var ed=Field54(p,"Memory text");ed.Text=ft;ed.Width=540;ed.TextWrapping=TextWrapping.Wrap;
   var acts=Row54(p);
   Btn54(acts,"Save",()=>SendCortex60("memory_edit",new Dict{{"id",rid},{"text",ed.Text}}));
   Btn54(acts,"Delete",()=>{if(Confirm541("Delete this memory record?"))SendCortex60("memory_delete",new Dict{{"id",rid}});});
  }
  Label54(p,"RECENT EVENTS    /    ACTIVE CONTEXT",14,Ice);
  foreach(var ev in Rows541(mem,"episodic").Take(4))Label54(p,Cap60(Val(ev,"summary"),130),15,White54);
  foreach(var ev in Rows541(mem,"working").Take(4))Label54(p,Val(ev,"key")+"   "+Cap60(Val(ev,"content"),90),14,Soft);
  var backups=Row54(p);
  Btn54(backups,"Local backup",()=>SendCortex60("backup61"));
  Btn54(backups,"Restore latest",()=>{if(Confirm541("Replace all five memory tiers with the most recent backup?"))SendCortex60("restore61");});
  Btn54(backups,"Study records",()=>StudyPlan541(true));
  Label54(p,"PROCEDURAL WORKFLOWS & PROSPECTIVE QUEUE",14,Ice);
  foreach(var pr in Rows541(mem,"procedural").Take(3))Label54(p,"Procedure: "+Val(pr,"task_name")+" (ok="+Val(pr,"success_count")+", conf="+Val(pr,"confidence")+")",14,Soft);
  foreach(var po in Rows541(mem,"prospective").Take(3))Label54(p,"Pending ("+Val(po,"kind")+"): "+Val(po,"title"),14,Soft);
  Btn54(p,"Clear all CORTEX memory",()=>{if(Confirm541("Erase all CORTEX working, episodic, semantic, procedural and prospective memory tables?"))SendCortex60("memory_clear",new Dict{{"tier","all"}});});
 }
 void RenderCortexGoals60(Panel p){
  Label54(p,"PERSISTENT GOAL MANAGEMENT",14,Amber);
  var gBox=Field54(p,"Objective title (e.g. Reach 180 marks in JEE Main)");
  var row=Row54(p);
  var msBox=Field54(row,"Milestones, comma separated");msBox.Width=310;
  var dlBox=Field54(row,"Deadline YYYY-MM-DD");dlBox.Width=145;
  Btn54(row,"Create goal",()=>{if(gBox.Text.Trim()!="")SendCortex60("goal_create",new Dict{{"title",gBox.Text.Trim()},{"milestones",msBox.Text.Trim()},{"deadline",dlBox.Text.Trim()}});});
  var goals=Rows541(cortexData60,"goals").ToList();
  if(goals.Count==0)Label54(p,"No goals created yet. Add one above or via voice.",14.5);
  foreach(var g in goals){
   string gid=Val(g,"id"),st=Val(g,"status");
   double pct=0;double.TryParse(Val(g,"progress_pct"),System.Globalization.NumberStyles.Float,System.Globalization.CultureInfo.InvariantCulture,out pct);
   Label54(p,Val(g,"title")+"   ["+st.ToUpperInvariant()+" · "+Math.Round(pct)+"%]"+(Val(g,"deadline")==""?"":"   ·   Due "+Val(g,"deadline")),16.5,White54);
   Mount(p,new ProgressBar{Height=4,Maximum=100,Value=Math.Max(0,Math.Min(100,pct)),Foreground=ColorOf(st=="paused"?Amber:Ice),Background=ColorOf("#153447"),BorderThickness=new Thickness(0),Margin=Gap(4,4)});
   if(Val(g,"next_action")!="")Label54(p,"Next: "+Val(g,"next_action"),14,Ice);
   var acts=Row54(p);
   Btn54(acts,st=="paused"?"Resume":"Pause",()=>SendCortex60("goal_status",new Dict{{"id",gid},{"status",st=="paused"?"active":"paused"}}));
   Btn54(acts,"Next milestone",()=>SendCortex60("goal_milestone",new Dict{{"id",gid},{"milestone",""}}));
   if(Val(g,"title").IndexOf("jee",StringComparison.OrdinalIgnoreCase)>=0)Btn54(acts,"Analyze JEE evidence",()=>SendCortex60("goal_jee_eval",new Dict{{"id",gid}}));
   Btn54(acts,"Delete",()=>{if(Confirm541("Delete this goal?"))SendCortex60("goal_delete",new Dict{{"id",gid}});});
  }
 }
 void RenderCortexDiagnostics60(Panel p){
  Label54(p,health541+"    /    "+provider+"  "+model+"     ·     "+lastLatencyMs+" ms",16,Ice);
  Label54(p,Health541()+"\nMicrophone   "+(mic?voice:"off")+"    /    "+lastFailure541,15,White54);
  Btn54(p,"Run health checks",()=>{Post("ping");SendCortex60("health61");Post("music");});
  Btn54(p,"Device tests and recovery",Diagnostics541);
  Label54(p,"ADAPTIVE ROUTING & VERIFICATION",14,Amber);
  var diag=SubDict60(cortexData60,"diagnostics");
  var lvls=SubDict60(diag,"by_level");
  Label54(p,"Total evaluated turns   "+Val(diag,"total")+"   ·   Local routing "+Val(diag,"local_pct")+"%\nTask success rate   "+Val(diag,"success_rate")+"%   ·   Verified rate "+Val(diag,"verification_rate")+"%   ·   Context failures "+Val(diag,"context_resolution_failures")
   +"\nReasoning tiers   L0:"+Val(lvls,"L0")+"  L1:"+Val(lvls,"L1")+"  L2:"+Val(lvls,"L2")+"  L3:"+Val(lvls,"L3")+"  L4:"+Val(lvls,"L4")+"  L5:"+Val(lvls,"L5"),15.5,White54);
  if(usage541!="")Label54(p,usage541,14,Ice);
  Label54(p,"METACOGNITIVE CAPABILITY REGISTRY",14,Ice);
  var caps=SubDict60(cortexData60,"capabilities");
  foreach(var kv in caps){
   var c=kv.Value as Dict;if(c==null)continue;
   string st=Val(c,"status");
   Label54(p,Val(c,"label")+":  "+st.Replace("_"," ").ToUpperInvariant()+(Val(c,"detail")==""?"":"   ·   "+Val(c,"detail")),14,st=="available"?Ice:st=="not_connected"?Soft:Amber);
  }
 }
 void RenderCortexPrivacy60(Panel p){
  var pol=SubDict60(SubDict60(cortexData60,"usage61"),"policy");
  Label54(p,"Microphone   "+(mic?voice:"disabled")+"     /     Background AI   "+(pol.Count==0?"unknown":True(pol,"background")?"allowed":"off"),15,White54);
  Btn54(p,"STARK screen capture   /   "+(excluded54?"protected":"visible to capture"),()=>{
   if(excluded54&&!Confirm541("Allow other apps to capture the STARK window?"))return;
   bool expose=excluded54;
   if(SetWindowDisplayAffinity(new System.Windows.Interop.WindowInteropHelper(centre).Handle,expose?0u:17u)){
    opts["Expose STARK"]=expose?1:0;Save54();excluded54=!expose;Cortex60("privacy",false);
   }else Notify("Windows could not change capture protection.");
  });
  bool stopped=True(cortexData60,"emergency_stopped");
  Label54(p,"SECURITY & EMERGENCY CONTROL",14,Amber);
  var secRow=Row54(p);
  var eBtn=Btn54(secRow,stopped?"RESET EMERGENCY STOP":"EMERGENCY STOP",()=>{if(stopped)SendCortex60("emergency_reset");else SendCortex60("emergency_stop");});
  eBtn.Background=ColorOf(stopped?"#2A5F3D":"#5C1C28");eBtn.Foreground=ColorOf(White54);
  var perms=SubDict60(cortexData60,"permissions");
  var permRow=Row54(p);
  bool scrOk=perms.Count==0||True(perms,"screen_inspection");
  bool autoOk=perms.Count==0||True(perms,"desktop_automation");
  Btn54(permRow,"Screen inspection: "+(scrOk?"ON":"OFF"),()=>SendCortex60("perm_set",new Dict{{"name","screen_inspection"},{"allowed",!scrOk}}));
  Btn54(permRow,"Automation: "+(autoOk?"ON":"OFF"),()=>SendCortex60("perm_set",new Dict{{"name","desktop_automation"},{"allowed",!autoOk}}));
  var pro=SubDict60(cortexData60,"proactive");
  bool proEn=pro.Count==0||True(pro,"enabled");
  Label54(p,"PROACTIVE INTELLIGENCE",14,Ice);
  var proRow=Row54(p);
  Btn54(proRow,"Proactive: "+(proEn?"ON":"OFF"),()=>SendCortex60("proactive_config",new Dict{{"enabled",!proEn}}));
  var qhBox=Field54(proRow,"Quiet HH:MM-HH:MM");qhBox.Width=140;qhBox.Text=Val(pro,"quiet_hours")==""?"23:00-07:00":Val(pro,"quiet_hours");
  Btn54(proRow,"Save quiet hours",()=>SendCortex60("proactive_config",new Dict{{"quiet_hours",qhBox.Text.Trim()}}));
  foreach(var sug in Rows541(pro,"active_suggestions").Take(3)){
   string sid=Val(sug,"id");
   Label54(p,"["+Val(sug,"delivery_mode")+"] "+Val(sug,"title"),14,White54);
   var sr=Row54(p);Btn54(sr,"Dismiss",()=>SendCortex60("proactive_dismiss",new Dict{{"id",sid}}));Btn54(sr,"Snooze 30m",()=>SendCortex60("proactive_snooze",new Dict{{"id",sid},{"minutes",30}}));
  }
  Label54(p,"EXCLUDED SENSITIVE APPS",14,Ice);
  var exRow=Row54(p);
  var exBox=Field54(exRow,"Comma separated process/app names");exBox.Width=360;exBox.Text=Values541(cortexData60,"excluded_apps");
  Btn54(exRow,"Save exclusions",()=>SendCortex60("excluded_apps",new Dict{{"apps",exBox.Text}}));
  Label54(p,"PERSONAL KNOWLEDGE INDEX",14,Ice);
  var kRow=Row54(p);
  Btn54(kRow,"Import document (.txt / .md / .pdf)",()=>{
   var d=new Microsoft.Win32.OpenFileDialog{Filter="Documents|*.txt;*.md;*.pdf;*.csv;*.json|All files|*.*"};
   if(d.ShowDialog()==true)SendCortex60("knowledge_import",new Dict{{"path",d.FileName}});
  });
  foreach(var doc in Rows541(cortexData60,"knowledge").Take(4)){
   string did=Val(doc,"id");
   var dr=Row54(p);
   Label54(dr,Val(doc,"title")+" ("+Val(doc,"chunk_count")+" chunks)",14,White54);
   Btn54(dr,"Remove",()=>SendCortex60("knowledge_remove",new Dict{{"id",did}}));
  }
  Label54(p,"RECENT SECURITY AUDIT LOG",14,Ice);
  foreach(var au in Rows541(cortexData60,"audit").Take(4))
   Label54(p,(True(au,"allowed")?"ALLOW ":"BLOCK ")+Val(au,"action")+" ["+Val(au,"risk")+"] "+Cap60(Val(au,"reason"),70),13,True(au,"allowed")?Soft:Amber);
 }
}

