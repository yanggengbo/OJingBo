// SPDX-License-Identifier: MPL-2.0
// Compiled with the in-box .NET Framework compiler. Runs as the interactive user.
using Microsoft.Win32;
using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

internal static class SetupBridge {
    const string Key = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\OJingBo";
    const string Display = "哦~鲸播";
    const string App = "OJingBo.exe";
    const string ListFile = "distribution.sha256";
    const StringComparison CI = StringComparison.OrdinalIgnoreCase;
    static readonly string[] Links = {
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), Display+".lnk"),
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), Display+".lnk")
    };

    static bool IsApp(string dir) {
        if (String.IsNullOrEmpty(dir) || !Path.IsPathRooted(dir)) return false;
        var root = Path.GetFullPath(Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "OJingBo"));
        if (!String.Equals(Path.GetDirectoryName(dir),root,CI) ||
            !Regex.IsMatch(Path.GetFileName(dir),@"^app-[0-9]+\.[0-9]+\.[0-9]+-[0-9]+$"))
            return false;
        for (DirectoryInfo d = new DirectoryInfo(dir); d != null; d=d.Parent)
            if (d.Exists && (d.Attributes & FileAttributes.ReparsePoint)!=0) return false;
        return true;
    }
    static string Digest(string file) {
        using (var alg = SHA256.Create())
        using (var f = File.OpenRead(file))
            return BitConverter.ToString(alg.ComputeHash(f)).Replace("-","").ToLowerInvariant();
    }
    static List<KeyValuePair<string,string>> Inventory(string dir) {
        var list = new List<KeyValuePair<string,string>>();
        string manifest = Path.Combine(dir,ListFile);
        if(!IsApp(dir) || (File.GetAttributes(manifest) & FileAttributes.ReparsePoint)!=0)
            throw new IOException("Unsafe package location.");
        foreach(string line in File.ReadAllLines(manifest)) {
            if (line.Length<67 || line.Substring(64,2)!="  ") throw new IOException("Invalid inventory");
            string name = line.Substring(66).Replace('/','\\');
            if (name.Contains(":") || Path.IsPathRooted(name) || name.Contains(".."))
                throw new IOException("Invalid package path");
            string p = Path.GetFullPath(Path.Combine(dir,name));
            if (!p.StartsWith(dir+"\\",CI)) throw new IOException("Path outside the package");
            string part=dir;
            foreach(string leaf in name.Split('\\')) {
                part=Path.Combine(part,leaf);
                if ((Directory.Exists(part) || File.Exists(part)) &&
                    (File.GetAttributes(part) & FileAttributes.ReparsePoint)!=0)
                    throw new IOException("Reparse point in the package");
            }
            list.Add(new KeyValuePair<string,string>(p,line.Substring(0,64)));
        }
        if(!list.Exists(item=>String.Equals(item.Key,Path.Combine(dir,App),CI)))
            throw new IOException("Missing main program");
        return list;
    }
    static void CleanFiles(string dir) {
        if (!IsApp(dir) || !File.Exists(Path.Combine(dir,ListFile))) return;
        var folders = new HashSet<string>();
        foreach(var item in Inventory(dir)) {
            if(File.Exists(item.Key) && Digest(item.Key)==item.Value) File.Delete(item.Key);
            var parent = Path.GetDirectoryName(item.Key);
            while(!String.Equals(parent,dir,CI)) {
                folders.Add(parent);
                parent=Path.GetDirectoryName(parent);
            }
        }
        var sorted=new List<string>(folders);
        sorted.Sort((a,b)=>b.Length.CompareTo(a.Length));
        foreach(string folder in sorted) {
            try { Directory.Delete(folder,false); } catch(IOException) { }
        }
        File.Delete(Path.Combine(dir,ListFile));
    }
    static dynamic Shortcut(string path) {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        return shell.CreateShortcut(path);
    }
    static bool Own(string link,string dir) {
        if (String.IsNullOrEmpty(dir) || !File.Exists(link) ||
            (File.GetAttributes(link) & FileAttributes.ReparsePoint)!=0) return false;
        return String.Equals((string)Shortcut(link).TargetPath,Path.Combine(dir,App),CI);
    }
    static void Register(string dir,string version,string old) {
        string exe=Path.Combine(dir,App);
        string un=Path.Combine(dir,"Uninstall.exe");
        var backups=new Dictionary<string,byte[]>();
        var values=new Dictionary<string,object>();
        using(var previous=Registry.CurrentUser.OpenSubKey(Key))
            if(previous!=null) foreach(string k in previous.GetValueNames()) values[k]=previous.GetValue(k);
        if(old!=null && !IsApp(old)) throw new IOException("Unknown previous installation");
        if (!File.Exists(un)) throw new IOException("Uninstaller missing");
        foreach(string link in Links) {
            if (File.Exists(link) && !Own(link,old))
                throw new IOException("Existing shortcut was preserved: "+link);
        }
        try {
            foreach(string link in Links) {
                Directory.CreateDirectory(Path.GetDirectoryName(link));
                backups[link]=File.Exists(link)?File.ReadAllBytes(link):null;
                dynamic shortcut=Shortcut(link);
                shortcut.TargetPath=exe;
                shortcut.Arguments="";
                shortcut.WorkingDirectory=dir;
                shortcut.IconLocation=exe+",0";
                shortcut.Description="哦~鲸播 · 本地 AI 视频修复";
                shortcut.Save();
                if(!Own(link,dir)) throw new IOException("Shortcut failed");
            }
            using(var key=Registry.CurrentUser.CreateSubKey(Key)) {
                key.SetValue("DisplayName",Display+"  /  O~JingBo");
                key.SetValue("DisplayVersion",version);
                key.SetValue("DisplayIcon",exe+",0");
                key.SetValue("InstallLocation",dir);
                key.SetValue("UninstallString","\""+un+"\"");
                key.SetValue("QuietUninstallString","\""+un+"\" /S");
                key.SetValue("NoModify",1);
                key.SetValue("NoRepair",1);
            }
        } catch {
            foreach(var pair in backups) {
                if(pair.Value==null) { if(Own(pair.Key,dir)) File.Delete(pair.Key); }
                else File.WriteAllBytes(pair.Key,pair.Value);
            }
            if(values.Count==0) Registry.CurrentUser.DeleteSubKey(Key,false);
            else using(var key=Registry.CurrentUser.CreateSubKey(Key))
                foreach(var pair in values) key.SetValue(pair.Key,pair.Value);
            throw;
        }
        if(old!=null && !String.Equals(old,dir,CI) && File.Exists(Path.Combine(old,ListFile))) {
            try {
                CleanFiles(old);
                File.Delete(Path.Combine(old,"Uninstall.exe"));
                Directory.Delete(old,false);
            } catch(Exception e) { Console.Error.WriteLine(e.Message); }
        }
    }
    static int Main(string[] args) {
        try {
            using(var guard=new Mutex(false,@"Local\OJingBo.Install")) {
                if(!guard.WaitOne(0)) return 6;
                string mode=args[0], dir=Path.GetFullPath(args[1]);
                if(!IsApp(dir)) return 2;
                string old=(string)Registry.GetValue(@"HKEY_CURRENT_USER\"+Key,"InstallLocation",null);
                switch(mode) {
                case "check":
                    foreach(var item in Inventory(dir))
                        if(Digest(item.Key)!=item.Value) return 3;
                    break;
                case "register":
                    Register(dir,args[2],old);
                    break;
                case "discard":
                    if(String.Equals(old,dir,CI)) return 4;
                    CleanFiles(dir);
                    break;
                case "uninstall":
                    if(String.Equals(old,dir,CI)) {
                        CleanFiles(dir);
                        foreach(string link in Links) if(Own(link,dir)) File.Delete(link);
                        Registry.CurrentUser.DeleteSubKey(Key,false);
                    }
                    break;
                default: return 5;
                }
                guard.ReleaseMutex();
                return 0;
            }
        } catch(Exception ex) {
            Console.Error.WriteLine(ex.Message);
            return 1;
        }
    }
}
