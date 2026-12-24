.class Lcom/sekironative/port/CheatsOverlayService$CloseClickListener;
.super Ljava/lang/Object;
.implements Landroid/view/View$OnClickListener;

.field final synthetic this$0:Lcom/sekironative/port/CheatsOverlayService;

.method constructor <init>(Lcom/sekironative/port/CheatsOverlayService;)V
    .registers 2
    iput-object p1, p0, Lcom/sekironative/port/CheatsOverlayService$CloseClickListener;->this$0:Lcom/sekironative/port/CheatsOverlayService;
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public onClick(Landroid/view/View;)V
    .registers 3
    iget-object v0, p0, Lcom/sekironative/port/CheatsOverlayService$CloseClickListener;->this$0:Lcom/sekironative/port/CheatsOverlayService;
    invoke-virtual {v0}, Lcom/sekironative/port/CheatsOverlayService;->toggleOverlay()V
    return-void
.end method
