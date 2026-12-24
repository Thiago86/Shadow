.class Lcom/sekironative/port/LauncherActivity$PlayClickListener;
.super Ljava/lang/Object;
.implements Landroid/view/View$OnClickListener;

.field final synthetic this$0:Lcom/sekironative/port/LauncherActivity;

.method constructor <init>(Lcom/sekironative/port/LauncherActivity;)V
    .registers 2
    iput-object p1, p0, Lcom/sekironative/port/LauncherActivity$PlayClickListener;->this$0:Lcom/sekironative/port/LauncherActivity;
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public onClick(Landroid/view/View;)V
    .registers 5

    # Get outer activity
    iget-object v0, p0, Lcom/sekironative/port/LauncherActivity$PlayClickListener;->this$0:Lcom/sekironative/port/LauncherActivity;

    # Check overlay permission first
    invoke-static {v0}, Landroid/provider/Settings;->canDrawOverlays(Landroid/content/Context;)Z
    move-result v3

    if-eqz v3, :no_perm

    # Start CheatsOverlayService BEFORE the game
    new-instance v1, Landroid/content/Intent;
    const-class v2, Lcom/sekironative/port/CheatsOverlayService;
    invoke-direct {v1, v0, v2}, Landroid/content/Intent;-><init>(Landroid/content/Context;Ljava/lang/Class;)V
    invoke-virtual {v0, v1}, Landroid/app/Activity;->startService(Landroid/content/Intent;)Landroid/content/ComponentName;

    :no_perm
    # Create intent for NativeActivity
    new-instance v1, Landroid/content/Intent;
    const-class v2, Landroid/app/NativeActivity;
    invoke-direct {v1, v0, v2}, Landroid/content/Intent;-><init>(Landroid/content/Context;Ljava/lang/Class;)V

    # Start NativeActivity
    invoke-virtual {v0, v1}, Landroid/app/Activity;->startActivity(Landroid/content/Intent;)V

    return-void
.end method
