using System;
using System.IO;
using System.Linq;
using System.Windows.Threading;
using System.Runtime.InteropServices;
using System.Windows.Interop;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shell;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;
using Forms = System.Windows.Forms;

internal static class AtlasWindow {
    const int WindowCornerPreference = 33;
    const int RoundWindowCorners = 2;
    [DllImport("user32.dll")]
    static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    static extern uint RegisterWindowMessage(string name);
    [DllImport("user32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool SetProp(IntPtr hwnd, string name, IntPtr value);
    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int size);
    [STAThread]
    static int Main(string[] args) {
        try {
            if (args.Length != 4) return 2;
            var application = new Application();
            var dir = AppDomain.CurrentDomain.BaseDirectory;
            Window window;
            using (var stream = File.OpenRead(Path.Combine(dir, "AtlasWindow.xaml")))
                window = (Window)XamlReader.Load(stream);
            var icon = new BitmapImage(new Uri(args[2]));
            window.Icon = icon;
            window.FontFamily = new FontFamily(new Uri(Path.GetDirectoryName(args[2]) + Path.DirectorySeparatorChar),
                                               "./#Xiaolai");
            var min = (Button)window.FindName("Minimize");
            var max = (Button)window.FindName("Maximize");
            var close = (Button)window.FindName("ExitWindow");
            var view = new WebView2();
            var restoreState = WindowState.Normal;
            bool exiting = false;
            Action show = delegate {
                if (exiting) return;
                if (!window.IsVisible) window.Show();
                if (window.WindowState == WindowState.Minimized) window.WindowState = restoreState;
                window.Activate();
                SetForegroundWindow(new WindowInteropHelper(window).Handle);
                view.Focus();
            };
            var trayMenu = new Forms.ContextMenuStrip();
            var trayIcon = new System.Drawing.Icon(Path.ChangeExtension(args[2], ".ico"));
            var tray = new Forms.NotifyIcon { Icon=trayIcon, Text="Sztuer", ContextMenuStrip=trayMenu };
            trayMenu.Items.Add("显示工作台", null, delegate { show(); });
            trayMenu.Items.Add("退出 Sztuer", null, delegate { exiting=true; application.Shutdown(); });
            tray.MouseClick += (s,e) => { if (e.Button == Forms.MouseButtons.Left) show(); };
            application.SessionEnding += delegate { exiting=true; };
            window.Closing += (s,e) => {
                if (!exiting) { e.Cancel=true; window.Hide(); }
            };
            uint showMessage = RegisterWindowMessage(args[3]);
            var navigation = (StackPanel)window.FindName("Navigation");
            foreach (Button button in navigation.Children) {
                button.Click += delegate {
                    view.Focus();
                    view.CoreWebView2.PostWebMessageAsString((string)button.Tag);
                };
            }
            window.SourceInitialized += delegate {
                var handle = new WindowInteropHelper(window).Handle;
                HwndSource.FromHwnd(handle).AddHook(delegate(IntPtr hwnd,int msg,IntPtr w,IntPtr l,ref bool handled) {
                    if ((uint)msg == showMessage) {
                        handled=true;
                        window.Dispatcher.BeginInvoke(show);
                    }
                    return IntPtr.Zero;
                });
                if (showMessage==0 || !SetProp(handle,args[3]+".Window",new IntPtr(1)))
                    throw new System.ComponentModel.Win32Exception();
                tray.Visible=true;
                int preference = RoundWindowCorners;
                DwmSetWindowAttribute(new WindowInteropHelper(window).Handle, WindowCornerPreference,
                                      ref preference, sizeof(int));
            };
            var frame = (Grid)window.FindName("Frame");
            ((Grid)window.FindName("BrowserArea")).Children.Add(view);
            min.Click += delegate { SystemCommands.MinimizeWindow(window); };
            max.Click += delegate {
                if (window.WindowState == WindowState.Maximized) SystemCommands.RestoreWindow(window);
                else SystemCommands.MaximizeWindow(window);
            };
            close.Click += delegate { window.Close(); };
            window.StateChanged += delegate {
                if (window.WindowState != WindowState.Minimized) restoreState=window.WindowState;
                bool full = window.WindowState == WindowState.Maximized;
                max.Content = full ? "\uE923" : "\uE922";
                max.ToolTip = full ? "还原" : "最大化";
                AutomationProperties.SetName(max, (string)max.ToolTip);
                frame.Margin = new Thickness(full ? SystemParameters.WindowResizeBorderThickness.Left + 4 : 0);
            };
            window.Width = Math.Min(window.Width, SystemParameters.WorkArea.Width);
            window.Height = Math.Min(window.Height, SystemParameters.WorkArea.Height);
            bool initializing=false;
            window.Loaded += async delegate {
                if (initializing) return;
                initializing=true;
                try {
                    var env = await CoreWebView2Environment.CreateAsync(null, args[1]);
                    await view.EnsureCoreWebView2Async(env);
                    var core = view.CoreWebView2;
                    core.NavigationStarting += (s,e) => { if (e.Uri != args[0]) e.Cancel = true; };
                    core.NewWindowRequested += (s,e) => {
                        e.Handled = true;
                        const string libraryUrl = "https://libraries.excalidraw.com/?theme=light&sort=default";
                        if (!e.IsUserInitiated || e.Uri != libraryUrl) return;
                        try {
                            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(libraryUrl) {
                                UseShellExecute = true
                            });
                        } catch (System.ComponentModel.Win32Exception) {
                            MessageBox.Show(window, "无法启动默认浏览器，请检查 Windows 默认应用设置。", "Sztuer · 素材库");
                        }
                    };
                    core.Settings.IsStatusBarEnabled = false;
                    core.Settings.AreDefaultContextMenusEnabled = false;
                    core.WebMessageReceived += (s,e) => {
                        if (e.Source != args[0]) return;
                        string message = e.TryGetWebMessageAsString();
                        if (message.StartsWith("dropPaths:")) {
                            var paths = e.AdditionalObjects.OfType<CoreWebView2File>()
                                .Select(file => Uri.EscapeDataString(file.Path));
                            core.PostWebMessageAsString(message + "|" + String.Join("|", paths));
                        } else if (message.StartsWith("dragFile:")) {
                            string path = message.Substring(9);
                            view.Dispatcher.BeginInvoke(DispatcherPriority.Input, new Action(delegate {
                                try {
                                    if ((GetAsyncKeyState(1) & 0x8000) != 0 && (File.Exists(path) || Directory.Exists(path))) {
                                        var transfer = new DataObject(DataFormats.FileDrop, new string[] {path});
                                        DragDrop.DoDragDrop(view, transfer, DragDropEffects.Copy);
                                    }
                                } catch (Exception ex) {
                                    core.PostWebMessageAsString("dragError:" + ex.Message);
                                } finally {
                                    core.PostWebMessageAsString("dragFinished");
                                }
                            }));
                        } else if (message.StartsWith("project:")) {
                            navigation.IsEnabled = true;
                            window.Title = "Sztuer · " + message.Substring(8);
                        } else if (message == "theme:dark" || message == "theme:light") {
                            bool dark = message == "theme:dark";
                            window.Resources["Surface"] = Brush(dark ? "#15151B" : "#FFFFFF");
                            window.Resources["Ink"] = Brush(dark ? "#F7F5FF" : "#29293B");
                            window.Resources["Hover"] = Brush(dark ? "#383B59" : "#E6EAFF");
                        }
                    };
                    core.Navigate(args[0]);
                } catch (Exception ex) {
                    File.WriteAllText(Path.Combine(Path.GetTempPath(), "AtlasWindow-startup.log"), ex.ToString());
                    MessageBox.Show(window, ex.Message, "Sztuer · WebView2 启动失败");
                    exiting=true;
                    application.Shutdown(1);
                }
            };
            window.Closed += delegate { tray.Visible=false; tray.Dispose(); trayMenu.Dispose(); trayIcon.Dispose(); view.Dispose(); };
            return application.Run(window);
        } catch (Exception ex) {
            File.WriteAllText(Path.Combine(Path.GetTempPath(), "AtlasWindow-startup.log"), ex.ToString());
            MessageBox.Show(ex.ToString(), "Sztuer · 窗口启动失败");
            return 1;
        }
    }
    static SolidColorBrush Brush(string hex) {
        return new SolidColorBrush((Color)ColorConverter.ConvertFromString(hex));
    }
}
