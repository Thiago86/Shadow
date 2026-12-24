.class Lcom/sekironative/port/CheatsOverlayService$CheatToggleListener;
.super Ljava/lang/Object;
.implements Landroid/widget/CompoundButton$OnCheckedChangeListener;

.field final synthetic this$0:Lcom/sekironative/port/CheatsOverlayService;
.field private cheatId:Ljava/lang/String;

.method constructor <init>(Lcom/sekironative/port/CheatsOverlayService;Ljava/lang/String;)V
    .registers 3
    iput-object p1, p0, Lcom/sekironative/port/CheatsOverlayService$CheatToggleListener;->this$0:Lcom/sekironative/port/CheatsOverlayService;
    iput-object p2, p0, Lcom/sekironative/port/CheatsOverlayService$CheatToggleListener;->cheatId:Ljava/lang/String;
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V
    return-void
.end method

.method public onCheckedChanged(Landroid/widget/CompoundButton;Z)V
    .registers 4
    
    iget-object v0, p0, Lcom/sekironative/port/CheatsOverlayService$CheatToggleListener;->cheatId:Ljava/lang/String;
    
    # Log the cheat toggle
    invoke-static {v0, p2}, Lcom/sekironative/port/CheatsOverlayService;->logCheat(Ljava/lang/String;Z)V
    
    # Save to SharedPreferences for persistence
    iget-object v1, p0, Lcom/sekironative/port/CheatsOverlayService$CheatToggleListener;->this$0:Lcom/sekironative/port/CheatsOverlayService;
    
    const-string v0, "sekiro_cheats"
    const/4 v1, 0x0
    iget-object v1, p0, Lcom/sekironative/port/CheatsOverlayService$CheatToggleListener;->this$0:Lcom/sekironative/port/CheatsOverlayService;
    invoke-virtual {v1, v0, v1}, Landroid/app/Service;->getSharedPreferences(Ljava/lang/String;I)Landroid/content/SharedPreferences;
    move-result-object v0
    invoke-interface {v0}, Landroid/content/SharedPreferences;->edit()Landroid/content/SharedPreferences$Editor;
    move-result-object v1
    iget-object v0, p0, Lcom/sekironative/port/CheatsOverlayService$CheatToggleListener;->cheatId:Ljava/lang/String;
    invoke-interface {v1, v0, p2}, Landroid/content/SharedPreferences$Editor;->putBoolean(Ljava/lang/String;Z)Landroid/content/SharedPreferences$Editor;
    invoke-interface {v1}, Landroid/content/SharedPreferences$Editor;->apply()V
    
    return-void
.end method
