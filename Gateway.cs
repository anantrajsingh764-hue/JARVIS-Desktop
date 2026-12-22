using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Dict=System.Collections.Generic.Dictionary<string,object>;

partial class JarvisOrb {
 bool gatewaySaved,gatewayPrimary;
 string gatewayInfo="";
 void GatewayStatus(Dict d){
  gatewaySaved=True(d,"saved");gatewayPrimary=True(d,"primary");gatewayInfo=Val(d,"text");
  if(pane=="OmniGPT")ShowPane(pane);
 }
 void GatewayPanel(){
  PrefTitle("OmniGPT Gateway    /    127.0.0.1:8000");
  Caption("Keep the gateway running on this laptop. Its browser session forwards your questions to the selected online service.");
  PrefTitle(gatewaySaved?"Saved key   ·   Leave blank to reuse":"Dashboard API key");
  var field=new PasswordBox{MaxLength=100,Padding=new Thickness(12,8,12,8),FontSize=16,Background=ColorOf("#1D304D"),Foreground=Brushes.White,BorderBrush=ColorOf("#395675"),CaretBrush=Brushes.White,Margin=new Thickness(3,0,3,10)};
  System.Windows.Automation.AutomationProperties.SetName(field,"OmniGPT key");
  Options.Children.Add(field);
  var primary=new CheckBox{Content="Use OmniGPT for general chat",FontSize=15,IsChecked=gatewayPrimary,Foreground=Brushes.White,Margin=new Thickness(3,5,1,6)};
  Options.Children.Add(primary);
  Caption("Test chat sends a short random code without your chat history. Saving with general chat on also runs this test.");
  Caption("Use Mark II restores the original AI and keeps your key. Ask OmniGPT remains available on demand.");
  var tests=new StackPanel{Orientation=Orientation.Horizontal};
  Options.Children.Add(tests);
  var note=PrefText(ready?gatewayInfo:"Waiting for Mark II…",14,"#8DDACF",true);Options.Children.Add(note);
  Action<string> submit=action=>{
   if(!ready){note.Text="Start Mark II first.";return;}
   try {
    Write(js.Serialize(new{kind="gateway",action,token=action=="connect"?field.Password:"",primary=primary.IsChecked==true}));
    field.Clear();note.Text=action=="original"?"Switching to Mark II…":action=="remove"?"Removing key…":"Checking gateway…";
   } catch{note.Text="Restart the engine in Settings.";}
  };
  tests.Children.Add(Compact("Use Mark II",()=>submit("original")));
  tests.Children.Add(Compact("Test chat",()=>submit("probe")));
  ActionBtn("Back",()=>ShowPane("Settings"));
  ActionBtn("Remove",()=>submit("remove"));
  ActionBtn("Save",()=>submit("connect"));
 }
}

