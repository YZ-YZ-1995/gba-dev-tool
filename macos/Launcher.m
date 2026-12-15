#import <Cocoa/Cocoa.h>

static NSString *const AppName = @"究极绿宝石开发工具";

static NSURL *toolFolder(void) {
    return NSBundle.mainBundle.bundleURL.URLByDeletingLastPathComponent;
}

static NSURL *pythonURL(void) {
    NSDictionary *env = NSProcessInfo.processInfo.environment;
    NSMutableOrderedSet *paths = [NSMutableOrderedSet orderedSet];
    NSString *override = env[@"GBA_TOOL_PYTHON"];
    if (override.length) [paths addObject:override.stringByExpandingTildeInPath];
    [paths addObject:[toolFolder().path stringByAppendingPathComponent:@".venv/bin/python3"]];
    [paths addObjectsFromArray:@[
        @"/opt/homebrew/bin/python3", @"/usr/local/bin/python3",
        @"/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
        [NSHomeDirectory() stringByAppendingPathComponent:@".cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"]
    ]];
    for (NSString *directory in [env[@"PATH"] componentsSeparatedByString:@":"]) {
        if (directory.isAbsolutePath) [paths addObject:[directory stringByAppendingPathComponent:@"python3"]];
    }
    for (NSString *path in paths) {
        if (!path.isAbsolutePath || ![NSFileManager.defaultManager isExecutableFileAtPath:path]) continue;
        NSTask *probe = [NSTask new];
        probe.executableURL = [NSURL fileURLWithPath:path];
        probe.arguments = @[@"-I", @"-S", @"-c", @"import sys; sys.exit(sys.version_info < (3, 11))"];
        probe.standardError = NSFileHandle.fileHandleWithNullDevice;
        if (![probe launchAndReturnError:nil]) continue;
        [probe waitUntilExit];
        if (probe.terminationStatus == 0) return probe.executableURL;
    }
    return nil;
}

static NSTask *webTask(NSURL *python, NSPipe *output) {
    NSTask *task = [NSTask new];
    task.executableURL = python;
    task.currentDirectoryURL = toolFolder();
    task.arguments = @[@"-I", @"-B", @"-X", @"utf8", @"run.py", @"web", @"--latest", @"--no-browser"];
    task.standardOutput = output;
    task.standardError = output;
    return task;
}

// Only accept the complete loopback URL announced by this instance of web_editor.py.
static NSURL *serverURL(NSString *log) {
    NSRange match = [log rangeOfString:@"(?m)^修改器：http://127\\.0\\.0\\.1:[0-9]{1,5}/\\n"
                              options:NSRegularExpressionSearch];
    if (match.location == NSNotFound) return nil;
    NSString *line = [log substringWithRange:match];
    NSURL *url = [NSURL URLWithString:[line substringWithRange:NSMakeRange(4, line.length - 5)]];
    return url.port.integerValue > 0 && url.port.integerValue <= 65535 ? url : nil;
}

@interface Launcher : NSObject <NSApplicationDelegate, NSWindowDelegate>
@property NSWindow *window;
@property NSTextField *status;
@property NSTextField *message;
@property NSButton *openButton;
@property NSButton *control;
@property NSTask *task;
@property NSURL *address;
@property BOOL stopping;
@property BOOL quitting;
@end

@implementation Launcher

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    NSMenu *bar = [NSMenu new];
    NSMenu *app = [NSMenu new];
    [bar addItemWithTitle:AppName action:NULL keyEquivalent:@""].submenu = app;
    [app addItemWithTitle:@"隐藏启动器" action:@selector(hide:) keyEquivalent:@"h"];
    [app addItemWithTitle:@"退出启动器" action:@selector(terminate:) keyEquivalent:@"q"];
    NSMenu *edit = [[NSMenu alloc] initWithTitle:@"编辑"];
    [bar addItemWithTitle:@"编辑" action:NULL keyEquivalent:@""].submenu = edit;
    [edit addItemWithTitle:@"复制" action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:@"全选" action:@selector(selectAll:) keyEquivalent:@"a"];
    NSApp.mainMenu = bar;

    self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 480, 212)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable
        backing:NSBackingStoreBuffered defer:NO];
    self.window.title = AppName;
    self.window.delegate = self;
    self.window.releasedWhenClosed = NO;
    NSView *view = self.window.contentView;
    NSImageView *icon = [NSImageView imageViewWithImage:NSApp.applicationIconImage];
    icon.frame = NSMakeRect(16, 111, 86, 86);
    [view addSubview:icon];

    self.status = [NSTextField labelWithString:@""];
    self.status.font = [NSFont systemFontOfSize:19 weight:NSFontWeightSemibold];
    self.status.frame = NSMakeRect(112, 158, 348, 28);
    [view addSubview:self.status];
    self.message = [NSTextField wrappingLabelWithString:@""];
    self.message.selectable = YES;
    self.message.frame = NSMakeRect(112, 104, 344, 48);
    [view addSubview:self.message];
    NSTextField *hint = [NSTextField labelWithString:@"关闭网页不会停止服务。停止服务或退出前，请先在网页中保存工程。"];
    hint.frame = NSMakeRect(24, 74, 436, 22);
    hint.font = [NSFont systemFontOfSize:12];
    hint.textColor = NSColor.secondaryLabelColor;
    [view addSubview:hint];

    self.control = [NSButton buttonWithTitle:@"启动服务" target:self action:@selector(toggle:)];
    self.control.frame = NSMakeRect(214, 18, 116, 36);
    [view addSubview:self.control];
    self.openButton = [NSButton buttonWithTitle:@"打开编辑器" target:self action:@selector(openPage:)];
    self.openButton.frame = NSMakeRect(330, 18, 132, 36);
    self.openButton.keyEquivalent = @"\r";
    [view addSubview:self.openButton];
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    [self start];
}

- (void)showError:(NSString *)reason {
    self.status.stringValue = @"无法启动编辑器";
    self.message.stringValue = reason;
    self.message.toolTip = reason;
    self.control.enabled = YES;
    self.control.title = @"重新启动";
}

- (void)start {
    self.status.stringValue = @"正在启动本机服务…";
    self.message.stringValue = @"正在查找 Python 3.11 或更高版本。";
    self.message.toolTip = nil;
    self.openButton.enabled = NO;
    self.control.enabled = NO;
    if (![NSFileManager.defaultManager isReadableFileAtPath:[toolFolder().path stringByAppendingPathComponent:@"run.py"]]) {
        [self showError:@"无法读取 run.py。请将应用放在开发工具根目录，并允许访问该文件夹。"];
        return;
    }
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSURL *python = pythonURL();
        dispatch_async(dispatch_get_main_queue(), ^{
            if (!python) {
                [self showError:@"请安装 Python 3.11 或更高版本，或使用 GBA_TOOL_PYTHON 指定解释器的完整路径。"];
                return;
            }
            [self launch:python];
        });
    });
}

- (void)launch:(NSURL *)python {
    NSPipe *output = [NSPipe pipe];
    NSTask *task = webTask(python, output);
    NSError *error;
    if (![task launchAndReturnError:&error]) {
        [self showError:error.localizedDescription];
        return;
    }
    self.task = task;
    self.message.stringValue = @"正在等待编辑器提供本机地址。";
    self.control.title = @"停止服务";
    self.control.enabled = YES;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        NSMutableData *buffer = [NSMutableData data];
        BOOL found = NO;
        while (YES) {
            @autoreleasepool {
                NSData *chunk = output.fileHandleForReading.availableData;
                if (chunk.length == 0) break;
                [buffer appendData:chunk];
                if (buffer.length > 16384) [buffer replaceBytesInRange:NSMakeRange(0, buffer.length - 16384) withBytes:NULL length:0];
                if (found) continue;
                NSString *text = [[NSString alloc] initWithData:buffer encoding:NSUTF8StringEncoding];
                NSURL *url = text ? serverURL(text) : nil;
                if (!url) continue;
                found = YES;
                dispatch_async(dispatch_get_main_queue(), ^{
                    if (self.stopping || !task.running) return;
                    self.address = url;
                    self.status.stringValue = @"本机服务运行中";
                    self.message.stringValue = url.absoluteString;
                    self.openButton.enabled = YES;
                    [self openPage:nil];
                });
            }
        }
        [task waitUntilExit];
        NSString *log = [[NSString alloc] initWithData:buffer encoding:NSUTF8StringEncoding];
        dispatch_async(dispatch_get_main_queue(), ^{
            self.task = nil;
            self.address = nil;
            self.openButton.enabled = NO;
            self.control.title = @"启动服务";
            self.control.enabled = YES;
            if (self.quitting) {
                [NSApp replyToApplicationShouldTerminate:YES];
                return;
            }
            if (self.stopping) {
                self.status.stringValue = @"服务已停止";
                self.message.stringValue = @"点击「启动服务」可以重新打开编辑器。";
            } else {
                NSString *reason = [[log stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]
                                    componentsSeparatedByString:@"\n"].lastObject;
                [self showError:reason.length ? reason : @"本机服务意外退出。"];
                self.message.toolTip = log;
            }
            self.stopping = NO;
        });
    });
}

- (void)openPage:(id)sender {
    if (self.address && ![NSWorkspace.sharedWorkspace openURL:self.address]) {
        self.message.stringValue = [@"请复制以下地址到浏览器打开：\n" stringByAppendingString:self.address.absoluteString];
    }
}

- (BOOL)confirmStop:(BOOL)quit {
    NSAlert *alert = [NSAlert new];
    alert.messageText = quit ? @"停止服务并退出？" : @"停止本机服务？";
    alert.informativeText = @"未保存的修改会丢失。请先在网页里保存工程。";
    [alert addButtonWithTitle:@"取消"];
    [alert addButtonWithTitle:quit ? @"停止并退出" : @"停止服务"];
    return [alert runModal] == NSAlertSecondButtonReturn;
}

- (void)stop {
    self.stopping = YES;
    self.control.enabled = self.openButton.enabled = NO;
    self.status.stringValue = @"正在停止本机服务…";
    NSTask *owned = self.task;
    if (owned.running) [owned interrupt];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 4 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        if (owned.running) [owned terminate];
    });
}

- (void)toggle:(id)sender {
    if (!self.task) [self start];
    else if ([self confirmStop:NO] && self.task) [self stop];
}

- (BOOL)windowShouldClose:(NSWindow *)sender {
    [NSApp terminate:nil];
    return NO;
}

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    if (!self.task) return NSTerminateNow;
    if (!self.stopping && ![self confirmStop:YES]) return NSTerminateCancel;
    if (!self.task) return NSTerminateNow;
    self.quitting = YES;
    if (!self.stopping) [self stop];
    return NSTerminateLater;
}
@end

int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc == 2 && strcmp(argv[1], "--check") == 0) {
            NSURL *python = pythonURL();
            if (!python) return 1;
            printf("Python: %s\n", python.fileSystemRepresentation);
            NSTask *check = webTask(python, [NSPipe pipe]);
            check.arguments = [check.arguments arrayByAddingObject:@"--help"];
            check.standardOutput = NSFileHandle.fileHandleWithStandardOutput;
            check.standardError = NSFileHandle.fileHandleWithStandardError;
            if (![check launchAndReturnError:nil]) return 1;
            [check waitUntilExit];
            return check.terminationStatus;
        }
        NSApplication *app = NSApplication.sharedApplication;
        __attribute__((objc_precise_lifetime)) Launcher *delegate = [Launcher new];
        app.delegate = delegate;
        [app run];
    }
    return 0;
}
