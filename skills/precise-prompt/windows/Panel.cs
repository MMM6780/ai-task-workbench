using System;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using WF=System.Windows.Forms;

internal sealed class ReviewWindow {
    internal readonly Window View;
    internal Action Confirm, Close;
    internal static Window Create(string name) {
        using (var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(name)){
            var win=(Window)XamlReader.Load(stream);
            win.SourceInitialized+=delegate{Host.KeepFocus(win);};
            return win;
        }
    }
    internal T El<T>(string id) where T:FrameworkElement {return (T)View.FindName(id);}
    internal ReviewWindow(){
        View=Create("Panel.xaml");
        El<Button>("CloseBtn").Click+=delegate{if(Close!=null)Close();};
        El<Button>("CancelBtn").Click+=delegate{if(Close!=null)Close();};
        El<Button>("ConfirmBtn").Click+=delegate{if(Confirm!=null)Confirm();};
    }
    void Visible(string id,bool show){El<FrameworkElement>(id).Visibility=show?Visibility.Visible:Visibility.Collapsed;}
    void Text(string id,string v){El<TextBlock>(id).Text=v??"";}
    internal void Fit(double width,double height) {
        View.Width=Math.Min(500,Math.Max(334,width-4));
        El<ScrollViewer>("Body").MaxHeight=Math.Min(510,Math.Max(94,height-175));
    }
    internal void Render(string original, Translation result,string notice,string action, string foot, bool pending, bool check){
        Text("SourceText",original);Visible("SourceGroup",!String.IsNullOrEmpty(original));
        Visible("DraftGroup",result!=null);Visible("BackGroup",result!=null&&!String.IsNullOrWhiteSpace(result.Back));
        Text("DraftText",result==null?"":result.Prompt);Text("BackText",result==null?"":result.Back);
        Visible("ProgressGroup",pending);Visible("Notice",!String.IsNullOrWhiteSpace(notice));Text("NoticeText",notice);
        Visible("ConfirmBtn",!String.IsNullOrEmpty(action)); Text("ActionText",action);Visible("Tick",check);
        System.Windows.Automation.AutomationProperties.SetName(El<Button>("ConfirmBtn"),action??"");
        Text("Foot",foot);
        El<Button>("CancelBtn").Content=(pending||action!=null&&action.StartsWith("确认"))?"取消":"关闭";
        El<ScrollViewer>("Body").ScrollToTop();
    }
    internal void Clear(){Render("",null,"",null,"",false,false);}
    internal static void Save(Window w,string file) {
        var item=(FrameworkElement)w.Content;
        item.Measure(new Size(w.Width,Double.PositiveInfinity));
        item.Arrange(new Rect(0,0,w.Width, Double.IsNaN(w.Height)?item.DesiredSize.Height:w.Height));item.UpdateLayout();
        var output=new RenderTargetBitmap((int)Math.Ceiling(w.Width*1.5),(int)Math.Ceiling((item.ActualHeight+item.Margin.Top+item.Margin.Bottom)*1.5),144,144,PixelFormats.Pbgra32);
        output.Render(item);
        var png=new PngBitmapEncoder();png.Frames.Add(BitmapFrame.Create(output));using(var f=File.Create(file))png.Save(f);
    }
}

internal sealed class PromptDock {
    readonly Window dock=ReviewWindow.Create("Dock.xaml");
    readonly ReviewWindow panel=new ReviewWindow();
    WF.NotifyIcon tray;
    DispatcherTimer clock;
    IntPtr target;
    Host.Box bounds;
    double zoom;
    Draft source;
    Translation answer;
    CancellationTokenSource job;
    DateTime validUntil;
    enum Mode { Idle, Reading, Translating, Review, Stale, Manual, Retry, Wrote, Copied, Writing }
    Mode state;
    bool manual;
    int epoch;
    bool paused;
    int x,y;
    DateTime lastPress;
    static readonly TimeSpan life=TimeSpan.FromMinutes(8);
    internal PromptDock(){
        panel.Close=Reset;
        panel.Confirm=Accept;
        var badge=(Border)dock.FindName("Badge");
        badge.MouseLeftButtonUp+=delegate{
            if(paused)return;
            if(state!=Mode.Idle){Reset();return;}
            if((DateTime.UtcNow-lastPress).TotalMilliseconds<350)return;
            lastPress=DateTime.UtcNow;
            Begin();
        };
        badge.MouseEnter+=delegate{badge.Opacity=.87;};
        badge.MouseLeave+=delegate{badge.Opacity=1;};
        panel.View.SizeChanged+=delegate{AlignPanel();};
        dock.SizeChanged+=delegate{Position();};
        tray=new WF.NotifyIcon();
        tray.Icon=System.Drawing.Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        tray.Text="精准提示词翻译器 · 确认填入，不发送";
        var menu=new WF.ContextMenuStrip();
        var show=new WF.ToolStripMenuItem("显示「译」按钮"); show.Checked=true;show.CheckOnClick=true;
        show.Click+=delegate{paused=!show.Checked;Reset();if(paused)dock.Hide();};
        menu.Items.Add(show);
        var startup=new WF.ToolStripMenuItem("登录 Windows 后启动");
        startup.Checked=Program.Autostart(null);startup.CheckOnClick=true;
        startup.Click+=delegate{startup.Checked=Program.Autostart(startup.Checked);};
        menu.Items.Add(startup);
        menu.Items.Add("使用说明",null,delegate{
            try{System.Diagnostics.Process.Start("notepad.exe","\""+Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"使用说明.txt")+"\"");}catch{}
        });
        menu.Items.Add(new WF.ToolStripSeparator());
        menu.Items.Add("退出翻译器",null,delegate{ Shutdown(); });
        tray.ContextMenuStrip=menu;tray.Visible=true;
        clock=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(160)};
        clock.Tick+=delegate{Tick();};clock.Start();
        Tick();
    }
    void Shutdown(){
        clock.Stop();Reset();tray.Visible=false;tray.Dispose();Application.Current.Shutdown();
    }
    void Reset(){
        epoch++;
        if(job!=null){job.Cancel();job=null;}
        state=Mode.Idle;
        panel.View.Hide();panel.Clear();
        answer=null; source=null; manual=false;
    }
    void Tick(){
        IntPtr active;Host.Box rect;
        if(paused || !Host.Current(out active,out rect)){
            if(state!=Mode.Idle)Reset();
            if(dock.IsVisible)dock.Hide();
            target=IntPtr.Zero;
            return;
        }
        if(active!=target && state!=Mode.Idle)Reset();
        if(state!=Mode.Idle && DateTime.UtcNow>validUntil)Reset();
        bool moved=active!=target||!rect.Equals(bounds)||!dock.IsVisible;
        target=active;bounds=rect;zoom=Host.Scale(active);
        if(moved)Position();
    }
    void Position(){
        if(target==IntPtr.Zero||paused)return;
        var wr=WF.Screen.FromHandle(target).WorkingArea;
        int right=Math.Min(bounds.Right,wr.Right),bottom=Math.Min(bounds.Bottom,wr.Bottom);
        x=right-(int)(61*zoom);y=bottom-(int)(121*zoom);
        int px=Math.Max(wr.Left+1,x),py=Math.Max(wr.Top+1,y);
        if(!dock.IsVisible){
            dock.Left=px/zoom;dock.Top=py/zoom;dock.Show();
            if(Program.shown!=null)Program.shown.Set();
        }
        Host.Move(dock,px,py);
        panel.Fit((right-Math.Max(bounds.Left,wr.Left))/zoom,(bottom-Math.Max(bounds.Top,wr.Top))/zoom);
        AlignPanel();
    }
    void AlignPanel(){
        if(target==IntPtr.Zero||!panel.View.IsVisible)return;
        var area=WF.Screen.FromHandle(target).WorkingArea;
        var v=panel.View;
        int w=(int)(v.ActualWidth*zoom),h=(int)(v.ActualHeight*zoom);
        int left=Math.Max(area.Left,x-w+(int)(7*zoom));
        int top=Math.Max(area.Top,Math.Min(y+(int)(54*zoom)-h,area.Bottom-h));
        Host.Move(v,left,top);
    }
    void Show(string msg,string action,string foot,bool loading,bool check) {
        validUntil=DateTime.UtcNow.Add(life);
        string orig=source==null?"":source.Text;
        panel.Render(orig,answer,msg,action,foot,loading,check);
        if(!panel.View.IsVisible) {
            panel.View.Left=x/zoom-panel.View.Width;
            panel.View.Top=Math.Max(bounds.Top/zoom,y/zoom-344);
            panel.View.Show();
        }
        panel.View.UpdateLayout();AlignPanel();
    }
    static bool IsGood(string text){
        return !String.IsNullOrWhiteSpace(text)&&text.Length<=24000 && text.IndexOf('\0')<0;
    }
    void Manual(string info){
        state=Mode.Manual;
        Show(info,"翻译剪贴板","只读取你复制的文字",false,false);
    }
    void Begin(){
        if(target==IntPtr.Zero||target!=Host.GetForegroundWindow())return;
        Reset(); state=Mode.Reading;var host=target;
        int n=epoch;
        Show(null,null,"读取当前输入框",true,false);
        Task.Run(delegate{return Draft.Read(host);}).ContinueWith(t=>{
            var problem=t.Exception;
            if(n!=epoch||state!=Mode.Reading)return;
            if(problem!=null||t.Result==null){
                Manual("请把光标放回底部输入框，再点「译」。如果仍无法读取，可先复制原话，再点下方按钮。");return;
            }
            source=t.Result;
            if(!IsGood(source.Text)){
                var msg=String.IsNullOrWhiteSpace(source.Text)?"先在输入框写下原话，再点「译」。也可以直接翻译已复制的文字。":"原话太长，请分段翻译。";
                source=null;Manual(msg);return;
            }
            Start();
        },TaskScheduler.FromCurrentSynchronizationContext());
    }
    void Start(){
        if(source==null || !IsGood(source.Text) || Host.GetForegroundWindow()!=target){Reset();return;}
        answer=null;state=Mode.Translating;
        Show(null,null,"原话保持不变",true,false);
        var run=new CancellationTokenSource();job=run;
        var n=epoch; var text=source.Text;
        Task.Run(delegate{return Translator.Run(text,run.Token);}).ContinueWith(t=>{
            var ex=t.Exception;run.Dispose();
            if(n!=epoch||state!=Mode.Translating)return;
            job=null;
            if(target!=Host.GetForegroundWindow()){Reset();return;}
            if(t.IsCanceled){Reset();return;}
            if(ex!=null || t.Result==null||!IsGood(t.Result.Prompt)){
                state=Mode.Retry;
                string msg=ex==null?"未获得完整译文，请重试。":ex.GetBaseException().Message;
                if(String.IsNullOrWhiteSpace(msg)||msg.Length>145)msg="本次翻译未完成，请重新尝试。";
                Show(msg,"重试","原话保持不变",false,false);return;
            }
            answer=t.Result;state=Mode.Review;
            bool fill=source.Writable&&!manual;
            Show(answer.Warning,fill?"确认填入":"确认复制",fill?"只填入，不发送":"复制后自行粘贴",false,true);
        },TaskScheduler.FromCurrentSynchronizationContext());
    }
    void Accept(){
        if(target==IntPtr.Zero||target!=Host.GetForegroundWindow())return;
        switch(state){
            case Mode.Manual:
                string copied="";
                try{copied=Clipboard.GetText(TextDataFormat.UnicodeText);}catch{}
                if(!IsGood(copied)){Manual("没有可用的文本。请先复制要翻译的原话。");return;}
                manual=true;source=new Draft(target,"",copied,null);Start();break;
            case Mode.Retry: Start();break;
            case Mode.Review:
                if(manual||!source.Writable){Copy(answer.Prompt);break;}
                Commit(false);break;
            case Mode.Stale:Copy(answer.Prompt);break;
            case Mode.Wrote: Commit(true);break;
            default:break;
        }
    }
    void Copy(string value){
        try {
            Clipboard.SetText(value,TextDataFormat.UnicodeText);
            state=Mode.Copied;Show(null,null,"已复制，请自行粘贴",false,false);
            validUntil=DateTime.UtcNow.AddSeconds(3);
        }catch{Show("剪贴板被占用，请稍后重试。","确认复制","原话保持不变",false,true);}
    }
    // Only the check button calls this method. No clicks, key presses or submission.
    void Commit(bool undo){
        var host=target;int n=epoch;
        Draft expected=undo?new Draft(host,source.Id,answer.Prompt,null):source;
        string replacement=undo?source.Text:answer.Prompt;
        state=Mode.Writing;
        Show(null,null,undo?"正在核对原输入框":"正在核对原话",false,false);
        Task.Run(delegate{return Draft.Read(host);}).ContinueWith(t=>{
            var ex=t.Exception;
            if(n!=epoch||state!=Mode.Writing || host!=Host.GetForegroundWindow())return;
            Draft current=ex!=null?null:t.Result;
            if(!expected.Same(current)){
                Fallback(undo,"输入框或原话已改变，未替换。请核对当前内容后重新翻译。");return;
            }
            try{
                if(!expected.Apply(current,replacement)){
                    Fallback(undo,"当前输入框不支持直接填入。");return;
                }
            }catch{
                Fallback(undo,"客户端未确认写入。请查看输入框，必要时复制。");return;
            }
            Task.Run(delegate{Thread.Sleep(155);return Draft.Read(host);}).ContinueWith(v=>{
                var err=v.Exception;
                if(n!=epoch || state!=Mode.Writing)return;
                Draft read=err==null?v.Result:null;
                if(read==null||read.Id!=source.Id||Draft.Normalize(read.Text)!=Draft.Normalize(replacement)){
                    Fallback(undo,"未能核实填入结果，请检查输入框。");return;
                }
                if(undo){Reset();return;}
                state=Mode.Wrote;
                answer.Prompt=read.Text;
                panel.Render("",null,null,"恢复原话","已填入，尚未发送",false,false);
                panel.View.UpdateLayout();AlignPanel();
                validUntil=DateTime.UtcNow.AddSeconds(14);
            },TaskScheduler.FromCurrentSynchronizationContext());
        },TaskScheduler.FromCurrentSynchronizationContext());
    }
    void Fallback(bool undo,string reason) {
        if(undo)answer=new Translation{Prompt=source.Text,Back="",Warning=""};
        state=Mode.Stale;
        Show(reason,undo?"复制原话":"复制提示词","不再自动写入",false,false);
    }
}
