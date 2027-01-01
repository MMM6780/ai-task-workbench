using System;
using System.IO;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Automation.Peers;
using System.Windows.Automation.Provider;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

internal static class Program {
    const string Gate=@"Local\PrecisePromptDock1";
    internal static EventWaitHandle shown;
    internal static bool Autostart(bool? enable){
        const string key=@"Software\Microsoft\Windows\CurrentVersion\Run";
        const string item="PrecisePromptDock";
        try{
            using(var sub=Registry.CurrentUser.OpenSubKey(key,enable.HasValue)){
                if(sub==null)return false;
                string path="\""+System.Reflection.Assembly.GetExecutingAssembly().Location+"\"";
                if(enable==true)sub.SetValue(item,path);
                if(enable==false && (string)sub.GetValue(item)==path)sub.DeleteValue(item,false);
                return String.Equals((string)sub.GetValue(item),path,StringComparison.OrdinalIgnoreCase);
            }
        }catch{return false;}
    }
    static void Check(bool value,string label){
        if(!value)throw new Exception("检查未通过 · "+label);
    }
    static void Test(){
        // All controls in this test are local, isolated and never displayed.
        var box=new TextBox{Text="看下两版有什么差别，千万别合到一起。"};
        var peer=new TextBoxAutomationPeer(box);
        var input=(IValueProvider)peer.GetPattern(PatternInterface.Value);
        int writes=0;
        Action<string> write=delegate(string s){writes++;input.SetValue(s);};
        var expected=new Draft((IntPtr)1,"session.a",box.Text,write);
        string orig=box.Text;
        var ui=new ReviewWindow();
        var result=new Translation{Prompt="对比两个版本的差异，禁止合并。",Back="只看两版哪里不同，不把它们合到一起。",Warning=""};
        ui.Render(orig,null,null,null,"原话保持不变",true,false);
        Check(ui.El<Button>("ConfirmBtn").Visibility==Visibility.Collapsed && input.Value==orig,"等待时原文");
        ui.Render(orig,result,null,"确认填入","只填入，不发送",false,true);
        Check(writes==0 && input.Value==orig,"预览未写入");
        ui.Close=ui.Clear;
        ui.El<Button>("CancelBtn").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Check(writes==0 && input.Value==orig && ui.El<TextBlock>("SourceText").Text=="","取消");
        Check(!expected.Apply(new Draft((IntPtr)2,expected.Id,orig,write),result.Prompt),"其他窗口");
        Check(!expected.Apply(new Draft((IntPtr)1,"session.b",orig,write),result.Prompt),"其他输入框");
        Check(!expected.Apply(new Draft((IntPtr)1,expected.Id,orig+"1",write),result.Prompt),"原文已改");
        Check(!expected.Apply(new Draft((IntPtr)1,expected.Id,orig,null),result.Prompt),"只读框");
        Check(!expected.Apply(expected,"")&&writes==0,"空译文");
        ui.Render(orig,result,null,"确认填入","只填入，不发送",false,true);
        ui.Confirm=delegate{expected.Apply(new Draft((IntPtr)1,expected.Id,input.Value,write),result.Prompt);};
        ui.El<Button>("ConfirmBtn").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        ui.El<Button>("ConfirmBtn").RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Check(input.Value==result.Prompt&&writes==1,"仅填提示词且防重复");
        Check(new Draft((IntPtr)1,expected.Id,result.Prompt,null).Apply(new Draft((IntPtr)1,expected.Id,input.Value,write),orig)&&input.Value==orig,"原文恢复");
        Check(Draft.Normalize("甲\r\n乙\n")=="甲\n乙","换行");
        var dock=ReviewWindow.Create("Dock.xaml");
        Check(dock.FindName("Badge")!=null,"按钮");
    }
    static void Icon(string file) {
        var badge=(FrameworkElement)ReviewWindow.Create("Dock.xaml").Content;
        badge.Measure(new Size(54,54));badge.Arrange(new Rect(0,0,54,54));badge.UpdateLayout();
        var bmp=new RenderTargetBitmap(216,216,384,384,PixelFormats.Pbgra32);
        bmp.Render(badge);
        var png=new PngBitmapEncoder();png.Frames.Add(BitmapFrame.Create(bmp));
        using(var b=new MemoryStream()){
            png.Save(b);
            using(var f=new BinaryWriter(File.Create(file))){
                f.Write((short)0);f.Write((short)1);f.Write((short)1);
                f.Write((byte)216);f.Write((byte)216);f.Write((short)0);f.Write((short)1);f.Write((short)32);
                f.Write((int)b.Length);f.Write(22);f.Write(b.ToArray());
            }
        }
    }
    static void Preview(string folder){
        var ui=new ReviewWindow();ui.Fit(540,720);
        ui.Render("给我看看这两个版本有什么区别，千万别合到一块儿。",new Translation{
            Prompt="对比两个版本，列出差异。不要合并这两个版本。",
            Back="看看两版哪里不同，把差别列出来。两版各自保留，不能合在一起。",Warning=""},null,"确认填入","只填入，不发送",false,true);
        ReviewWindow.Save(ui.View,Path.Combine(folder,"确认预览.png"));
        ReviewWindow.Save(ReviewWindow.Create("Dock.xaml"),Path.Combine(folder,"译.png"));
        ui.Fit(345,490);
        ui.Render("给我比较这三版再选两个，原文件别动。",new Translation{Prompt="对比三个版本并选出两个，保留原文件不变。", Back="挑两个出来，不改这三份原文件。"},"需要先选定比较标准。","确认填入","只填入，不发送",false,true);
        ReviewWindow.Save(ui.View,Path.Combine(folder,"窄屏预览.png"));
    }
    [STAThread] public static int Main(string[] args){
        Host.Dpi();
        if(args.Length>0 && args[0]=="--status"){
            try{using(var h=EventWaitHandle.OpenExisting(Gate+"Seen"))return h.WaitOne(0)?0:4;}
            catch{return 5;}
        }
        try{
            var app=new Application{ShutdownMode=ShutdownMode.OnExplicitShutdown};
            if(args.Length>0){
                switch(args[0]){
                    case "--self-test":Test();return 0;
                    case "--preview":Preview(args[1]);return 0;
                    case "--make-icon":Icon(args[1]);return 0;
                    default:return 2;
                }
            }
            bool fresh;
            using(var one=new Mutex(true,Gate,out fresh)){
                if(!fresh)return 0;
                using(shown=new EventWaitHandle(false,EventResetMode.ManualReset,Gate+"Seen")){
                    var dock=new PromptDock();
                    app.Run();GC.KeepAlive(dock);
                }
            }
            return 0;
        }catch(Exception e){
            if(args.Length!=0)Console.Error.WriteLine(e);
            else MessageBox.Show("启动失败，请核对文件是否完整。","精准提示词翻译器",MessageBoxButton.OK,MessageBoxImage.Warning);
            return 1;
        }
    }
}
