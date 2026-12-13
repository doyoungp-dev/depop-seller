/* Depop Seller on a Mac: the app's main program, Depop Seller.app/Contents/MacOS/depop-seller.
 *
 * A real Mac app with its own window, so the Dock, a minimised window, full screen and Mission
 * Control all show Depop Seller with its icon - not Google Chrome - and there is one icon, nothing
 * to install, and no bouncing. It:
 *   1. shows its window at once ("Starting Depop Seller..."),
 *   2. uses the app if it is already running, or starts it: Contents/Resources/depop-seller.sh
 *      (it finds the project, sets it up the first time, and runs the Python server), with
 *      DEPOP_NATIVE_WINDOW=1 so the server opens no Chrome window of its own,
 *   3. shows the pages in Apple's web view (WKWebView, the engine Safari uses).
 * Depop's pages, chrome:// pages and every other outside link open in Google Chrome (the Chrome
 * helper lives there) or the default browser. File pickers, drag and drop, alert/confirm/prompt and
 * downloads (Shop's Export CSV goes to Downloads) are handled here, since a web view has none of
 * them by itself. Closing the window tells the server (POST /closing), which stops on its own once
 * nothing is running - the same rule as every other window of the app.
 *
 * The app is committed signed (ad hoc, identified by its bundle id rather than its exact bytes), so
 * macOS can keep the seller's "allow access to the Desktop" answer across updates. Releases never
 * change a byte of the bundle; after changing anything in it, sign it again on a Mac:
 *   xattr -cr "Depop Seller.app"
 *   codesign --force --sign - --identifier dev.doyoungp.depopseller \
 *            -r='designated => identifier "dev.doyoungp.depopseller"' "Depop Seller.app"
 * tests/test_mac_app.py checks the signature on macOS.
 *
 * It must stay a universal binary (Apple silicon + Intel): a main program without Apple silicon
 * code makes a Mac without Rosetta refuse the app. Rebuild it on a Mac after changing this file:
 *   clang -Os -fobjc-arc -arch arm64 -arch x86_64 -mmacosx-version-min=11.0 \
 *         -framework Cocoa -framework WebKit \
 *         -o "Depop Seller.app/Contents/MacOS/depop-seller" installer/mac_app.m
 *   strip -x "Depop Seller.app/Contents/MacOS/depop-seller"
 */

#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>

// Where the app answers. DEPOP_APP_ORIGIN points the window at another copy, for checking a change
// on demo data without touching the seller's own app; a double-click never sets it.
static NSString *Origin(void) {
    NSString *set = NSProcessInfo.processInfo.environment[@"DEPOP_APP_ORIGIN"];
    return set.length ? set : @"http://127.0.0.1:8765";
}

static NSString *LoadingPage(NSString *line) {
    return [NSString stringWithFormat:
        @"<!doctype html><meta charset=utf-8><body style=\"margin:0;height:100vh;display:flex;"
         "align-items:center;justify-content:center;font:15px -apple-system,sans-serif;"
         "color:#6b6b6b;background:#f6f3ee\">%@</body>", line];
}

@interface AppDelegate : NSObject <NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate>
@property(strong) NSWindow *window;
@property(strong) WKWebView *web;
@property(strong) NSTask *server;
@property(assign) BOOL loaded;
@property(assign) BOOL toldClosing;
@end

@implementation AppDelegate

#pragma mark - starting

- (void)applicationDidFinishLaunching:(NSNotification *)note {
    // Versions before this window kept the script next to this program. An update from one of them
    // leaves that copy behind, and an extra file there breaks the app's signature: remove it.
    [NSFileManager.defaultManager removeItemAtPath:[NSBundle.mainBundle.executablePath.stringByDeletingLastPathComponent
                                                    stringByAppendingPathComponent:@"depop-seller.sh"]
                                             error:nil];
    [self buildMenu];
    NSRect frame = NSMakeRect(0, 0, 1360, 900);
    NSRect screen = NSScreen.mainScreen.visibleFrame;
    frame.size.width = MIN(frame.size.width, screen.size.width);
    frame.size.height = MIN(frame.size.height, screen.size.height);
    self.window = [[NSWindow alloc] initWithContentRect:frame
                                              styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable |
                                                        NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
                                                backing:NSBackingStoreBuffered
                                                  defer:NO];
    self.window.title = @"Depop Seller";
    self.window.delegate = self;
    self.window.releasedWhenClosed = NO;
    self.window.minSize = NSMakeSize(720, 500);
    [self.window center];
    [self.window setFrameAutosaveName:@"DepopSellerMain"];      // reopens where the seller left it

    WKWebViewConfiguration *config = [WKWebViewConfiguration new];
    config.preferences.javaScriptCanOpenWindowsAutomatically = YES;
    self.web = [[WKWebView alloc] initWithFrame:frame configuration:config];
    self.web.navigationDelegate = self;
    self.web.UIDelegate = self;
    self.web.allowsMagnification = YES;
    self.window.contentView = self.web;
    [self.web loadHTMLString:LoadingPage(@"Starting Depop Seller&hellip;") baseURL:nil];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];

    [self serverAnswers:^(BOOL up) {
        if (!up) [self startServer];
        [self waitForServer:0];
    }];
}

- (void)serverAnswers:(void (^)(BOOL up))done {
    NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:[NSURL URLWithString:[Origin() stringByAppendingString:@"/version"]]];
    request.timeoutInterval = 1.5;
    request.cachePolicy = NSURLRequestReloadIgnoringLocalCacheData;
    [[NSURLSession.sharedSession dataTaskWithRequest:request
                                   completionHandler:^(NSData *data, NSURLResponse *response, NSError *error) {
        BOOL up = error == nil && [(NSHTTPURLResponse *)response statusCode] == 200;
        dispatch_async(dispatch_get_main_queue(), ^{ done(up); });
    }] resume];
}

- (void)startServer {
    NSString *script = [NSBundle.mainBundle pathForResource:@"depop-seller" ofType:@"sh"];
    if (script == nil) {
        [self fail:@"Depop Seller is incomplete: its launcher is missing. Download it again from its project page."];
        return;
    }
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:@"/bin/bash"];
    task.arguments = @[ script ];
    NSMutableDictionary *env = [NSProcessInfo.processInfo.environment mutableCopy];
    env[@"DEPOP_NATIVE_WINDOW"] = @"1";                          // the server opens no window itself
    task.environment = env;
    task.standardInput = NSFileHandle.fileHandleWithNullDevice;
    task.standardOutput = NSFileHandle.fileHandleWithNullDevice;   // the script logs to its own file
    task.standardError = NSFileHandle.fileHandleWithNullDevice;
    NSError *error = nil;
    if (![task launchAndReturnError:&error]) {
        [self fail:[NSString stringWithFormat:@"Depop Seller could not start.\n\n%@", error.localizedDescription]];
        return;
    }
    self.server = task;
}

- (void)waitForServer:(int)tries {
    if (self.loaded) return;
    if (self.server != nil && !self.server.isRunning) {
        // The launcher stopped before the server answered: it has already shown the seller why
        // (Python missing, setup failed, the folder could not be found). Nothing more to show.
        [NSApp terminate:nil];
        return;
    }
    if (tries == 20)                                             // 5 s: the first start sets itself up
        [self.web loadHTMLString:LoadingPage(@"Setting up Depop Seller &ndash; the first time takes a minute or two&hellip;") baseURL:nil];
    [self serverAnswers:^(BOOL up) {
        if (up) {
            self.loaded = YES;
            [self.web loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:[Origin() stringByAppendingString:@"/hub"]]]];
        } else {
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 250 * NSEC_PER_MSEC), dispatch_get_main_queue(), ^{
                [self waitForServer:tries + 1];
            });
        }
    }];
}

- (void)fail:(NSString *)message {
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Depop Seller";
    alert.informativeText = message;
    [alert runModal];
    [NSApp terminate:nil];
}

#pragma mark - closing

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)app {
    return YES;
}

- (void)applicationWillTerminate:(NSNotification *)note {
    [self tellClosing];
}

- (void)windowWillClose:(NSNotification *)note {
    [self tellClosing];
}

// The pages send this themselves when they unload, but a closing web view may not get to; asking
// here as well is harmless. The server stops once nothing is running (or carries on if the window
// comes back within seconds). Waits at most a second, so quitting never hangs.
- (void)tellClosing {
    if (self.toldClosing || !self.loaded) return;
    self.toldClosing = YES;
    NSMutableURLRequest *request = [NSMutableURLRequest requestWithURL:[NSURL URLWithString:[Origin() stringByAppendingString:@"/closing"]]];
    request.HTTPMethod = @"POST";
    request.timeoutInterval = 1;
    dispatch_semaphore_t sent = dispatch_semaphore_create(0);
    [[NSURLSession.sharedSession dataTaskWithRequest:request
                                   completionHandler:^(NSData *d, NSURLResponse *r, NSError *e) {
        dispatch_semaphore_signal(sent);
    }] resume];
    dispatch_semaphore_wait(sent, dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC));
}

#pragma mark - links

static BOOL IsOurs(NSURL *url) {
    NSString *scheme = url.scheme.lowercaseString;
    if ([scheme isEqualToString:@"about"] || [scheme isEqualToString:@"data"] || [scheme isEqualToString:@"blob"])
        return YES;
    return [scheme isEqualToString:@"http"] && ([url.host isEqualToString:@"127.0.0.1"] || [url.host isEqualToString:@"localhost"])
           && [url.port isEqual:[NSURL URLWithString:Origin()].port];
}

// Depop's pages and chrome:// go to Google Chrome, where the Chrome helper works; anything else to
// the default browser.
- (void)openOutside:(NSURL *)url {
    NSString *host = url.host.lowercaseString ?: @"";
    BOOL chrome = [url.scheme.lowercaseString isEqualToString:@"chrome"] || [host isEqualToString:@"depop.com"]
                  || [host hasSuffix:@".depop.com"];
    NSURL *app = chrome ? [NSWorkspace.sharedWorkspace URLForApplicationWithBundleIdentifier:@"com.google.Chrome"] : nil;
    if (app != nil) {
        [NSWorkspace.sharedWorkspace openURLs:@[ url ]
                         withApplicationAtURL:app
                                configuration:[NSWorkspaceOpenConfiguration configuration]
                            completionHandler:nil];
    } else {
        [NSWorkspace.sharedWorkspace openURL:url];
    }
}

- (void)webView:(WKWebView *)webView
    decidePolicyForNavigationAction:(WKNavigationAction *)action
                    decisionHandler:(void (^)(WKNavigationActionPolicy))decision {
    NSURL *url = action.request.URL;
    if (url == nil || IsOurs(url)) {
        decision(WKNavigationActionPolicyAllow);
        return;
    }
    [self openOutside:url];
    decision(WKNavigationActionPolicyCancel);
}

// window.open and target="_blank": our own pages stay in this window, anything else goes outside.
- (WKWebView *)webView:(WKWebView *)webView
    createWebViewWithConfiguration:(WKWebViewConfiguration *)configuration
               forNavigationAction:(WKNavigationAction *)action
                    windowFeatures:(WKWindowFeatures *)features {
    NSURL *url = action.request.URL;
    if (url != nil && IsOurs(url))
        [webView loadRequest:action.request];
    else if (url != nil)
        [self openOutside:url];
    return nil;
}

// A page that cannot be reached (the server stopped): say so instead of a blank window.
- (void)webView:(WKWebView *)webView didFailProvisionalNavigation:(WKNavigation *)nav withError:(NSError *)error {
    if (error.code == NSURLErrorCancelled) return;
    [webView loadHTMLString:LoadingPage(@"Depop Seller has stopped. Close this window and open Depop Seller again.") baseURL:nil];
}

#pragma mark - downloads (Shop > Export CSV)

- (void)webView:(WKWebView *)webView
    decidePolicyForNavigationResponse:(WKNavigationResponse *)response
                      decisionHandler:(void (^)(WKNavigationResponsePolicy))decision {
    NSHTTPURLResponse *http = [response.response isKindOfClass:NSHTTPURLResponse.class] ? (NSHTTPURLResponse *)response.response : nil;
    NSString *disposition = [http valueForHTTPHeaderField:@"Content-Disposition"] ?: @"";
    if ([disposition.lowercaseString hasPrefix:@"attachment"]) {
        decision(WKNavigationResponsePolicyCancel);
        [self download:response.response.URL name:response.response.suggestedFilename ?: @"download"];
        return;
    }
    decision(WKNavigationResponsePolicyAllow);
}

- (void)download:(NSURL *)url name:(NSString *)name {
    [[NSURLSession.sharedSession dataTaskWithURL:url completionHandler:^(NSData *data, NSURLResponse *r, NSError *error) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (data == nil) return;
            NSURL *folder = [NSFileManager.defaultManager URLsForDirectory:NSDownloadsDirectory inDomains:NSUserDomainMask].firstObject;
            NSString *stem = name.stringByDeletingPathExtension, *ext = name.pathExtension;
            NSURL *target = [folder URLByAppendingPathComponent:name];
            for (int i = 2; [NSFileManager.defaultManager fileExistsAtPath:target.path]; i++)   // never overwrite
                target = [folder URLByAppendingPathComponent:[NSString stringWithFormat:@"%@ (%d).%@", stem, i, ext]];
            if ([data writeToURL:target atomically:YES])
                [NSWorkspace.sharedWorkspace activateFileViewerSelectingURLs:@[ target ]];
        });
    }] resume];
}

#pragma mark - what a browser would show

- (void)webView:(WKWebView *)webView
    runOpenPanelWithParameters:(WKOpenPanelParameters *)parameters
              initiatedByFrame:(WKFrameInfo *)frame
             completionHandler:(void (^)(NSArray<NSURL *> *))done {
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.canChooseFiles = YES;
    panel.canChooseDirectories = parameters.allowsDirectories;
    panel.allowsMultipleSelection = parameters.allowsMultipleSelection;
    [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse result) {
        done(result == NSModalResponseOK ? panel.URLs : nil);
    }];
}

- (void)webView:(WKWebView *)webView
    runJavaScriptAlertPanelWithMessage:(NSString *)message
                      initiatedByFrame:(WKFrameInfo *)frame
                     completionHandler:(void (^)(void))done {
    NSAlert *alert = [NSAlert new];
    alert.messageText = message;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse r) { done(); }];
}

- (void)webView:(WKWebView *)webView
    runJavaScriptConfirmPanelWithMessage:(NSString *)message
                        initiatedByFrame:(WKFrameInfo *)frame
                       completionHandler:(void (^)(BOOL))done {
    NSAlert *alert = [NSAlert new];
    alert.messageText = message;
    [alert addButtonWithTitle:@"OK"];
    [alert addButtonWithTitle:@"Cancel"];
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse r) {
        done(r == NSAlertFirstButtonReturn);
    }];
}

- (void)webView:(WKWebView *)webView
    runJavaScriptTextInputPanelWithPrompt:(NSString *)prompt
                              defaultText:(NSString *)defaultText
                         initiatedByFrame:(WKFrameInfo *)frame
                        completionHandler:(void (^)(NSString *))done {
    NSAlert *alert = [NSAlert new];
    alert.messageText = prompt;
    [alert addButtonWithTitle:@"OK"];
    [alert addButtonWithTitle:@"Cancel"];
    NSTextField *field = [[NSTextField alloc] initWithFrame:NSMakeRect(0, 0, 360, 24)];
    field.stringValue = defaultText ?: @"";
    alert.accessoryView = field;
    [alert beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse r) {
        done(r == NSAlertFirstButtonReturn ? field.stringValue : nil);
    }];
    [alert.window makeFirstResponder:field];
}

#pragma mark - menus (copy and paste need the Edit menu)

- (void)reload:(id)sender {
    [self.web reload];
}

- (void)buildMenu {
    NSMenu *bar = [NSMenu new];
    NSMenu *app = [[NSMenu alloc] initWithTitle:@"Depop Seller"];
    [app addItemWithTitle:@"Hide Depop Seller" action:@selector(hide:) keyEquivalent:@"h"];
    NSMenuItem *others = [app addItemWithTitle:@"Hide Others" action:@selector(hideOtherApplications:) keyEquivalent:@"h"];
    others.keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagOption;
    [app addItemWithTitle:@"Show All" action:@selector(unhideAllApplications:) keyEquivalent:@""];
    [app addItem:NSMenuItem.separatorItem];
    [app addItemWithTitle:@"Quit Depop Seller" action:@selector(terminate:) keyEquivalent:@"q"];

    NSMenu *edit = [[NSMenu alloc] initWithTitle:@"Edit"];
    [edit addItemWithTitle:@"Undo" action:@selector(undo:) keyEquivalent:@"z"];
    NSMenuItem *redo = [edit addItemWithTitle:@"Redo" action:@selector(redo:) keyEquivalent:@"z"];
    redo.keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagShift;
    [edit addItem:NSMenuItem.separatorItem];
    [edit addItemWithTitle:@"Cut" action:@selector(cut:) keyEquivalent:@"x"];
    [edit addItemWithTitle:@"Copy" action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:@"Paste" action:@selector(paste:) keyEquivalent:@"v"];
    [edit addItemWithTitle:@"Select All" action:@selector(selectAll:) keyEquivalent:@"a"];

    NSMenu *view = [[NSMenu alloc] initWithTitle:@"View"];
    NSMenuItem *reload = [view addItemWithTitle:@"Reload" action:@selector(reload:) keyEquivalent:@"r"];
    reload.target = self;
    [view addItem:NSMenuItem.separatorItem];
    NSMenuItem *full = [view addItemWithTitle:@"Enter Full Screen" action:@selector(toggleFullScreen:) keyEquivalent:@"f"];
    full.keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagControl;

    NSMenu *window = [[NSMenu alloc] initWithTitle:@"Window"];
    [window addItemWithTitle:@"Minimize" action:@selector(performMiniaturize:) keyEquivalent:@"m"];
    [window addItemWithTitle:@"Zoom" action:@selector(performZoom:) keyEquivalent:@""];
    [window addItemWithTitle:@"Close" action:@selector(performClose:) keyEquivalent:@"w"];

    for (NSMenu *menu in @[ app, edit, view, window ]) {
        NSMenuItem *item = [NSMenuItem new];
        item.submenu = menu;
        [bar addItem:item];
    }
    NSApp.mainMenu = bar;
    NSApp.windowsMenu = window;
}

@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSApplication *app = NSApplication.sharedApplication;
        app.activationPolicy = NSApplicationActivationPolicyRegular;
        AppDelegate *delegate = [AppDelegate new];
        app.delegate = delegate;
        [app run];
    }
    return 0;
}
