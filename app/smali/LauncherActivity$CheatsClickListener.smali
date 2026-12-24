.class public Lcom/sekironative/port/LauncherActivity$CheatsClickListener;
.super Ljava/lang/Object;
.implements Landroid/view/View$OnClickListener;

.field private activity:Lcom/sekironative/port/LauncherActivity;

.method public constructor <init>(Lcom/sekironative/port/LauncherActivity;)V
    .registers 2
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    iput-object p1, p0, Lcom/sekironative/port/LauncherActivity$CheatsClickListener;->activity:Lcom/sekironative/port/LauncherActivity;
    return-void
.end method

.method public onClick(Landroid/view/View;)V
    .registers 6

    iget-object v0, p0, Lcom/sekironative/port/LauncherActivity$CheatsClickListener;->activity:Lcom/sekironative/port/LauncherActivity;

    # Check overlay permission
    invoke-static {v0}, Landroid/provider/Settings;->canDrawOverlays(Landroid/content/Context;)Z
    move-result v1

    if-nez v1, :has_permission

    # No permission - open overlay permission screen with package URI
    new-instance v1, Landroid/content/Intent;
    const-string v2, "android.settings.action.MANAGE_OVERLAY_PERMISSION"
    const-string v3, "package:com.sekironative.port"
    invoke-static {v3}, Landroid/net/Uri;->parse(Ljava/lang/String;)Landroid/net/Uri;
    move-result-object v3
    invoke-direct {v1, v2, v3}, Landroid/content/Intent;-><init>(Ljava/lang/String;Landroid/net/Uri;)V
    invoke-virtual {v0, v1}, Landroid/app/Activity;->startActivity(Landroid/content/Intent;)V

    # Toast
    const-string v2, "Ative a permissao e volte"
    const/4 v3, 0x1
    invoke-static {v0, v2, v3}, Landroid/widget/Toast;->makeText(Landroid/content/Context;Ljava/lang/CharSequence;I)Landroid/widget/Toast;
    move-result-object v4
    invoke-virtual {v4}, Landroid/widget/Toast;->show()V
    goto :done

    :has_permission
    # Has permission - show toast confirming
    const-string v2, "Cheats ativados! Clique JOGAR"
    const/4 v3, 0x0
    invoke-static {v0, v2, v3}, Landroid/widget/Toast;->makeText(Landroid/content/Context;Ljava/lang/CharSequence;I)Landroid/widget/Toast;
    move-result-object v4
    invoke-virtual {v4}, Landroid/widget/Toast;->show()V

    :done
    return-void
.end method
