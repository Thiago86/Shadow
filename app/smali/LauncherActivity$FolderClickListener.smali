.class Lcom/sekironative/port/LauncherActivity$FolderClickListener;
.super Ljava/lang/Object;
.implements Landroid/view/View$OnClickListener;

.field final synthetic this$0:Lcom/sekironative/port/LauncherActivity;

.method constructor <init>(Lcom/sekironative/port/LauncherActivity;)V
    .registers 2
    iput-object p1, p0, Lcom/sekironative/port/LauncherActivity$FolderClickListener;->this$0:Lcom/sekironative/port/LauncherActivity;
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public onClick(Landroid/view/View;)V
    .registers 4

    iget-object v0, p0, Lcom/sekironative/port/LauncherActivity$FolderClickListener;->this$0:Lcom/sekironative/port/LauncherActivity;

    # Open folder picker with ACTION_OPEN_DOCUMENT_TREE
    new-instance v1, Landroid/content/Intent;
    const-string v2, "android.intent.action.OPEN_DOCUMENT_TREE"
    invoke-direct {v1, v2}, Landroid/content/Intent;-><init>(Ljava/lang/String;)V

    # startActivityForResult with request code 100
    const/16 v2, 0x64
    invoke-virtual {v0, v1, v2}, Landroid/app/Activity;->startActivityForResult(Landroid/content/Intent;I)V

    return-void
.end method
