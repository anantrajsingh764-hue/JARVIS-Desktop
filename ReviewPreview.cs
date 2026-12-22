using System;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.IO;
partial class JarvisOrb {
 static void AssertUI(bool ok,string message){if(!ok)throw new InvalidOperationException(message);}
 void CheckTrayBoot(){
   passed=HasTray && !IsVisible;
   exiting=true;
   Application.Current.Shutdown(passed?0:3);
 }
 void TestGalaxy(){throw new NotSupportedException("Galaxy diagnostics require the original test suite.");}
 void CheckBackground(){throw new NotSupportedException("Background diagnostics require the original test suite.");}
 static byte[] MakeSyntheticAlbumPng(){
   var v=new DrawingVisual();
   using(var dc=v.RenderOpen()){
     dc.DrawRectangle(new LinearGradientBrush(Colors.Indigo,Colors.DarkCyan,45),null,new Rect(0,0,256,256));
     dc.DrawEllipse(Brushes.MistyRose,null,new Point(168,96),42,42);
   }
   return PreviewPixels(v,256,256);
 }
 static byte[] PreviewPixels(Visual v,int width,int height){
   var bitmap=new RenderTargetBitmap(width,height,96,96,PixelFormats.Pbgra32);
   bitmap.Render(v);
   var enc=new PngBitmapEncoder();enc.Frames.Add(BitmapFrame.Create(bitmap));
   using(var stream=new MemoryStream()){enc.Save(stream);return stream.ToArray();}
 }
 void StepAuroraFrames(string mode,double level,bool compact){
   state=mode;pulse=level;
   for(var i=0;i<4;i++)OnAuroraRenderTick(this,EventArgs.Empty);
 }
 void CaptureAuroraWindow(Window window,FrameworkElement element,string file,string theme){
   window.UpdateLayout();element.UpdateLayout();
   File.WriteAllBytes(file,PreviewPixels(element,Math.Max(1,(int)Math.Ceiling(element.ActualWidth)),Math.Max(1,(int)Math.Ceiling(element.ActualHeight))));
 }
}
