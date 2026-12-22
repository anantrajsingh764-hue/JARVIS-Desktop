using System;
using System.Windows;
using System.Windows.Controls;
using System.Linq;
using System.Collections.Generic;
using Dict=System.Collections.Generic.Dictionary<string,object>;
partial class JarvisOrb {
 static double Num61(Dict d,string k){
  double n;return double.TryParse(Val(d,k),System.Globalization.NumberStyles.Float,System.Globalization.CultureInfo.InvariantCulture,out n)?n:0;
 }
 void Bar61(Panel p,string title,double n,double max,string ink){
  Label54(p,title,14,White54);
  Mount(p,new ProgressBar{Height=6,Maximum=Math.Max(1,max),Value=Math.Max(0,n),Foreground=ColorOf(ink),Background=ColorOf("#193547"),BorderThickness=new Thickness(0),Margin=Gap(5,3)});
 }
 void FusionPanel63(Panel p){
  var f=SubDict60(cortexData60,"fusion63");
  if(f.Count==0)return;
  var box=new StackPanel{Margin=Gap(4,4)};
  var card=Frame54(box);card.Background=ColorOf("#112334");Mount(p,card);
  var hdr=Row54(box);
  bool conn=ready&&!failed&&True(f,"opensky_connected"),avail=True(f,"opensky_available"),takeover=True(f,"takeover_detected");
  string connTxt=conn?"CONNECTED":(avail?"STANDBY":"UNAVAILABLE");
  Label54(hdr,"FUSION 6.5.1  /  OPENSKY "+Val(f,"opensky_version")+"  ·  "+connTxt,14.5,conn?"#5EFFBA":(avail?Ice:Amber));
  Btn54(hdr,"Cancel visual task",()=>SendCortex60("fusion_cancel"));
  var fApi=SubDict60(f,"api_usage");
  string task=Val(f,"current_task");if(task=="")task="Idle";
  string capSt=Val(f,"opensky_capture_status");if(capSt=="")capSt="Disabled (Security Review)";
  Label54(box,"Action Engine  "+Val(f,"active_engine")+"   ·   Visual Sensor  "+Val(f,"visual_sensor")+"   ·   Opensky Capture  "+capSt,13.5,White54);
  Label54(box,"Progress  "+Val(f,"action_step")+" / "+Val(f,"action_limit")+"   ·   Verify  "+Val(f,"verification_status")+(takeover?"   ·   USER TAKEOVER":""),13.5,takeover?Amber:White54);
  Label54(box,"Task  "+task+"   ·   Today total "+Val(fApi,"total_calls")+" / visual calls this session "+Val(fApi,"opensky_calls")+" (cache "+Val(fApi,"opensky_cache_hits")+")",13,Soft);
 }
 void Usage61(Panel p){
  FusionPanel63(p);
  var u=SubDict60(cortexData60,"usage61");var policy=SubDict60(u,"policy");var left=SubDict60(u,"left");var used=SubDict60(u,"used");
  var top=Row54(p);Label54(top,"API INTELLIGENCE   /   6.5.1 FUSION  ·  LOCAL BUDGETS  /  PROVIDER ERRORS",15,Ice);
  Btn54(top,"Refresh",()=>SendCortex60("snapshot"));
  if(policy.Count==0){Label54(p,"No ledger received. Check the backend connection.",16,Soft);return;}

  string rateSt=Val(u,"rate_status");if(rateSt=="")rateSt="Ready";
  double recS=Num61(u,"recovery_s");
  string statusLine="Scheduler   "+rateSt+(recS>0?" (recovering in "+recS.ToString("0")+"s)":"")+"   ·   Concurrency "+Val(u,"active_concurrent")+" / "+Val(u,"max_concurrent")+"   ·   Queue "+Val(u,"queue_len");
  Label54(p,statusLine,14.5,recS>0?Amber:"#5EFFBA");

  Label54(p,"API requests only   ·   Failed "+Val(u,"failed_requests")+"   ·   Pending "+Val(u,"pending")+"   ·   Task verification is shown separately",13,Soft);
  var row=Row54(p);
  foreach(var item in new[]{"attempts","success","input","output"}){
   var v=new StackPanel{Width=110,Margin=Gap(3,6)};
   var b=Frame54(v);b.Background=ColorOf("#14283C");Mount(row,b);
   Label54(v,item.ToUpperInvariant(),12,Soft);
   Label54(v,Num61(u,item).ToString("N0"),21,White54);
  }
  double n=Num61(u,"commands"),cloud=Num61(u,"cloud"),a=Num61(u,"attempts");
  if(n>0){
   Bar61(p,String.Format("Local  {0:P0}     /     Cloud  {1:P0}     ·     {2} commands",(n-cloud)/n,cloud/n,n),n-cloud,n,Ice);
   Label54(p,String.Format("{0:N0} tokens/command  ·  {1} ms avg latency  ·  Cache hits {2}  ·  Dedup {3}",(Num61(u,"input")+Num61(u,"output"))/n,Val(u,"latency"),Val(u,"cache_hits"),Val(u,"dedup_hits")),14,Soft);
  }else{
   Label54(p,"No completed commands today  ·  Cache hits "+Val(u,"cache_hits")+"  ·  Dedup "+Val(u,"dedup_hits"),14.5,Soft);
  }
  foreach(var pair in SubDict60(u,"providers"))Bar61(p,pair.Key.ToUpperInvariant()+"     "+pair.Value+" of "+a+" attempts",Convert.ToDouble(pair.Value),a,"#829CFF");

  Label54(p,"Last request   "+(Val(u,"last")==""?"None recorded":Val(u,"last"))+"\nCached tok   "+Val(u,"cached")+"    ·    Thinking   "+Val(u,"thinking")+"    ·    Tool input   "+Val(u,"tool")+"    ·    Estimated attempts   "+Val(u,"estimated")+"    ·    Retries "+Val(u,"retries")+"  Fallbacks "+Val(u,"fallback"),14,White54);
  Label54(p,"60s Rolling rate   "+Val(u,"rpm_current")+" RPM   ·   "+Val(u,"tpm_current")+" TPM   ·   "+(True(u,"priced")?"Est. cost $"+Num61(u,"cost").ToString("F5"):"Cost unpriced"),14,Soft);
  if(Val(u,"errors")!="")Label54(p,"Recent errors   "+Val(u,"errors"),14,Amber);

  Label54(p,"REMAINING BUDGET   /   CONFIGURED SAFE CEILINGS",14,Ice);
  double uDay=Num61(used,"day"),pDay=Math.Max(1,Num61(policy,"day"));
  double uHr=Num61(used,"hour"),pHr=Math.Max(1,Num61(policy,"hour"));
  double uSess=Num61(used,"session"),pSess=Math.Max(1,Num61(policy,"session"));
  Bar61(p,"Daily "+uDay+" / "+pDay+"  (Left "+Val(left,"day")+")     ·     Hour "+uHr+" / "+pHr+"  (Left "+Val(left,"hour")+")     ·     Session "+uSess+" / "+pSess+"  (Left "+Val(left,"session")+")",uDay,pDay,uDay>=pDay*0.85?Amber:"#5EFFBA");

  var models=SubDict60(u,"models");
  if(models.Count>0){
   Label54(p,"MODEL ROUTING TIERS   /   PER-MODEL SAFETY CAPS",14,Ice);
   var order=new List<string>{"gemini-3.1-flash-lite","gemini-3.8-flash","gemini-3.6-flash","gemini-helium"};
   foreach(var kv in models)if(!order.Contains(kv.Key))order.Add(kv.Key);
   foreach(string mn in order){
    if(!models.ContainsKey(mn))continue;
    var md=models[mn] as Dict;if(md==null)continue;
    string circ=Val(md,"circuit");if(circ=="")circ="CLOSED";
    double cd=Num61(md,"cooldown_s"),rpdU=Num61(md,"used_today"),rpdMax=Math.Max(1,Num61(md,"safe_rpd")),rpmU=Num61(md,"rpm_60s"),rpmMax=Num61(md,"safe_rpm");
    string tierTag="Tier "+Val(md,"tier");
    string circTxt=circ=="OPEN"?("CIRCUIT OPEN ("+cd.ToString("0")+"s)"):("CLOSED  RPM "+rpmU+"/"+rpmMax+"  ·  TPM "+Val(md,"tpm_60s")+"/"+Val(md,"tpm_limit"));
    Bar61(p,mn+"  ["+tierTag+"]  —  RPD "+rpdU+"/"+rpdMax+" (Left est "+Val(md,"remaining_rpd_est")+")  ·  "+circTxt,rpdU,rpdMax,circ=="OPEN"?Amber:(mn=="gemini-3.1-flash-lite"?Ice:"#829CFF"));
   }
  }
  string qn=Val(u,"quota_note");
  if(qn!="")Label54(p,qn,12.5,Soft);

  var form=new StackPanel();
  var fields=new Dictionary<string,TextBox>();
  var flags=new Dictionary<string,CheckBox>();
  var mode=new ComboBox{ItemsSource=new[]{"Eco","Balanced","Intelligence"},SelectedItem=Val(policy,"mode"),Margin=Gap(5,6),Padding=Gap(10,5),FontSize=16};
  Mount(form,mode);
  foreach(string field in new[]{"session|Session requests","hour|Rolling hour requests","day|Daily requests","max_concurrent|Max concurrent cloud","context|Context estimate","tokens|Request tokens incl. output","actions|Automation actions (1–30)","alert|Daily alert % (0 off)","provider|Provider ID or configured","model|Model ID (blank for default)","input_rate|Input USD / million","output_rate|Output USD / million","dollars|Daily USD estimate (0 off)"}){
   var parts=field.Split('|');var r=Row54(form);
   Label54(r,parts[1],15,Soft).Width=240;
   var box=Field54(r,parts[1]);box.Width=295;box.Text=Val(policy,parts[0]);fields.Add(parts[0],box);
  }
  Label54(form,Val(u,"available"),14,Ice);
  Label54(form,"Configured safe ceilings prevent RPM bursts & protect daily quotas without extra API checks.",14,Soft);
  foreach(string item in new[]{"fallback|Allow configured fallback models and providers","background|Allow background AI requests","personal|Include relevant personal context in cloud prompts","vision|Allow requested images in cloud vision calls"}){
   var parts=item.Split('|');flags.Add(parts[0],Mount(form,new CheckBox{Content=parts[1],Foreground=ColorOf(White54),IsChecked=True(policy,parts[0]),Margin=Gap(10,8),FontSize=15}));
  }
  Btn54(form,"Apply policy",()=>{
   var d=new Dict{{"mode",mode.SelectedItem.ToString()}};
   foreach(var pair in fields)d[pair.Key]=pair.Value.Text.Trim();
   foreach(var pair in flags)d[pair.Key]=pair.Value.IsChecked==true;
   SendCortex60("policy61",new Dict{{"policy",d}});
  });
  Mount(p,new Expander{Header="Policy   /   "+Val(policy,"mode")+"    ·    Budgets, concurrency and privacy",Content=form,Foreground=ColorOf(Ice),Margin=Gap(2,12),FontSize=17});
 }
 void Timeline61(Panel p){
  Label54(p,"LIVE TIMELINE   /   "+(phase541==""?"STANDBY":phase541.ToUpperInvariant()),15,Ice);
  foreach(string s in events541.AsEnumerable().Reverse().Take(7))Label54(p,"●    "+s,14,White54);
  if(operation541!="")Btn54(p,"Cancel current operation",()=>Post("silence"));
 }
}

