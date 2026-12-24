.class public Lcom/sekironative/port/CheatsOverlayService;
.super Landroid/app/Service;

.field private windowManager:Landroid/view/WindowManager;
.field private floatButton:Landroid/widget/Button;
.field private panel:Landroid/widget/LinearLayout;

.method public constructor <init>()V
    .registers 1
    invoke-direct {p0}, Landroid/app/Service;-><init>()V
    return-void
.end method

.method public onBind(Landroid/content/Intent;)Landroid/os/IBinder;
    .registers 2
    const/4 v0, 0x0
    return-object v0
.end method

.method public onCreate()V
    .registers 3
    invoke-super {p0}, Landroid/app/Service;->onCreate()V
    const-string v0, "window"
    invoke-virtual {p0, v0}, Landroid/app/Service;->getSystemService(Ljava/lang/String;)Ljava/lang/Object;
    move-result-object v0
    check-cast v0, Landroid/view/WindowManager;
    iput-object v0, p0, Lcom/sekironative/port/CheatsOverlayService;->windowManager:Landroid/view/WindowManager;
    invoke-direct {p0}, Lcom/sekironative/port/CheatsOverlayService;->createFloatButton()V
    invoke-direct {p0}, Lcom/sekironative/port/CheatsOverlayService;->createPanel()V
    return-void
.end method

.method private createFloatButton()V
    .registers 6

    new-instance v0, Landroid/widget/Button;
    invoke-direct {v0, p0}, Landroid/widget/Button;-><init>(Landroid/content/Context;)V
    const-string v1, "CHEATS"
    invoke-virtual {v0, v1}, Landroid/widget/Button;->setText(Ljava/lang/CharSequence;)V
    const v1, -0x5f00
    invoke-virtual {v0, v1}, Landroid/widget/Button;->setTextColor(I)V
    const v1, 0xcc000000
    invoke-virtual {v0, v1}, Landroid/widget/Button;->setBackgroundColor(I)V
    const/high16 v1, 0x41400000
    const/4 v2, 0x0
    invoke-virtual {v0, v2, v1}, Landroid/widget/Button;->setTextSize(IF)V
    iput-object v0, p0, Lcom/sekironative/port/CheatsOverlayService;->floatButton:Landroid/widget/Button;

    new-instance v1, Lcom/sekironative/port/CheatsOverlayService$CloseClickListener;
    invoke-direct {v1, p0}, Lcom/sekironative/port/CheatsOverlayService$CloseClickListener;-><init>(Lcom/sekironative/port/CheatsOverlayService;)V
    invoke-virtual {v0, v1}, Landroid/widget/Button;->setOnClickListener(Landroid/view/View$OnClickListener;)V

    new-instance v3, Landroid/view/WindowManager$LayoutParams;
    invoke-direct {v3}, Landroid/view/WindowManager$LayoutParams;-><init>()V
    const/4 v1, -0x2
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->width:I
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->height:I
    const/16 v1, 0x7d8
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->type:I
    const/16 v1, 0x28
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->flags:I
    const/4 v1, -0x3
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->format:I
    const/16 v1, 0x35
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->gravity:I

    iget-object v4, p0, Lcom/sekironative/port/CheatsOverlayService;->windowManager:Landroid/view/WindowManager;
    invoke-interface {v4, v0, v3}, Landroid/view/WindowManager;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V
    return-void
.end method

.method private createPanel()V
    .registers 10

    new-instance v0, Landroid/widget/LinearLayout;
    invoke-direct {v0, p0}, Landroid/widget/LinearLayout;-><init>(Landroid/content/Context;)V
    const/4 v1, 0x1
    invoke-virtual {v0, v1}, Landroid/widget/LinearLayout;->setOrientation(I)V
    const v1, 0xdd000000
    invoke-virtual {v0, v1}, Landroid/widget/LinearLayout;->setBackgroundColor(I)V
    const/16 v1, 0x20
    invoke-virtual {v0, v1, v1, v1, v1}, Landroid/widget/LinearLayout;->setPadding(IIII)V
    iput-object v0, p0, Lcom/sekironative/port/CheatsOverlayService;->panel:Landroid/widget/LinearLayout;

    # Title
    new-instance v2, Landroid/widget/TextView;
    invoke-direct {v2, p0}, Landroid/widget/TextView;-><init>(Landroid/content/Context;)V
    const-string v3, "CHEATS - SEKIRO"
    invoke-virtual {v2, v3}, Landroid/widget/TextView;->setText(Ljava/lang/CharSequence;)V
    const v3, -0x5f00
    invoke-virtual {v2, v3}, Landroid/widget/TextView;->setTextColor(I)V
    const/high16 v3, 0x41a00000
    const/4 v4, 0x0
    invoke-virtual {v2, v4, v3}, Landroid/widget/TextView;->setTextSize(IF)V
    const/16 v3, 0x11
    invoke-virtual {v2, v3}, Landroid/widget/TextView;->setGravity(I)V
    new-instance v5, Landroid/widget/LinearLayout$LayoutParams;
    const/4 v6, -0x1
    const/4 v7, -0x2
    invoke-direct {v5, v6, v7}, Landroid/widget/LinearLayout$LayoutParams;-><init>(II)V
    const/16 v8, 0x14
    iput v8, v5, Landroid/widget/LinearLayout$LayoutParams;->bottomMargin:I
    invoke-virtual {v0, v2, v5}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V

    # Cheats
    const-string v3, "Vida Infinita (HP)"
    invoke-direct {p0, v0, v3}, Lcom/sekironative/port/CheatsOverlayService;->addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V
    const-string v3, "Postura Infinita"
    invoke-direct {p0, v0, v3}, Lcom/sekironative/port/CheatsOverlayService;->addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V
    const-string v3, "Ataque Mortal"
    invoke-direct {p0, v0, v3}, Lcom/sekironative/port/CheatsOverlayService;->addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V
    const-string v3, "Sen Infinito"
    invoke-direct {p0, v0, v3}, Lcom/sekironative/port/CheatsOverlayService;->addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V
    const-string v3, "Itens Infinitos"
    invoke-direct {p0, v0, v3}, Lcom/sekironative/port/CheatsOverlayService;->addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V
    const-string v3, "Pontos de Habilidade"
    invoke-direct {p0, v0, v3}, Lcom/sekironative/port/CheatsOverlayService;->addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V
    const-string v3, "Sem Dragonrot"
    invoke-direct {p0, v0, v3}, Lcom/sekironative/port/CheatsOverlayService;->addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V
    const-string v3, "Ressurreicao Infinita"
    invoke-direct {p0, v0, v3}, Lcom/sekironative/port/CheatsOverlayService;->addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V

    # Close
    new-instance v2, Landroid/widget/Button;
    invoke-direct {v2, p0}, Landroid/widget/Button;-><init>(Landroid/content/Context;)V
    const-string v3, "FECHAR"
    invoke-virtual {v2, v3}, Landroid/widget/Button;->setText(Ljava/lang/CharSequence;)V
    const v3, -0x10000
    invoke-virtual {v2, v3}, Landroid/widget/Button;->setTextColor(I)V

    new-instance v9, Lcom/sekironative/port/CheatsOverlayService$CloseClickListener;
    invoke-direct {v9, p0}, Lcom/sekironative/port/CheatsOverlayService$CloseClickListener;-><init>(Lcom/sekironative/port/CheatsOverlayService;)V
    invoke-virtual {v2, v9}, Landroid/widget/Button;->setOnClickListener(Landroid/view/View$OnClickListener;)V

    new-instance v5, Landroid/widget/LinearLayout$LayoutParams;
    invoke-direct {v5, v6, v7}, Landroid/widget/LinearLayout$LayoutParams;-><init>(II)V
    const/16 v8, 0x14
    iput v8, v5, Landroid/widget/LinearLayout$LayoutParams;->topMargin:I
    invoke-virtual {v0, v2, v5}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V

    # Panel params
    new-instance v3, Landroid/view/WindowManager$LayoutParams;
    invoke-direct {v3}, Landroid/view/WindowManager$LayoutParams;-><init>()V
    const/4 v1, -0x2
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->width:I
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->height:I
    const/16 v1, 0x7d8
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->type:I
    const/16 v1, 0x20
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->flags:I
    const/4 v1, -0x3
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->format:I
    const/16 v1, 0x11
    iput v1, v3, Landroid/view/WindowManager$LayoutParams;->gravity:I

    # Start HIDDEN
    const/16 v1, 0x8
    invoke-virtual {v0, v1}, Landroid/widget/LinearLayout;->setVisibility(I)V

    iget-object v4, p0, Lcom/sekironative/port/CheatsOverlayService;->windowManager:Landroid/view/WindowManager;
    invoke-interface {v4, v0, v3}, Landroid/view/WindowManager;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V
    return-void
.end method

.method private addCheatToggle(Landroid/widget/LinearLayout;Ljava/lang/String;)V
    .registers 9

    new-instance v0, Landroid/widget/LinearLayout;
    invoke-direct {v0, p0}, Landroid/widget/LinearLayout;-><init>(Landroid/content/Context;)V
    const/4 v1, 0x0
    invoke-virtual {v0, v1}, Landroid/widget/LinearLayout;->setOrientation(I)V
    const/16 v1, 0x13
    invoke-virtual {v0, v1}, Landroid/widget/LinearLayout;->setGravity(I)V

    new-instance v2, Landroid/widget/TextView;
    invoke-direct {v2, p0}, Landroid/widget/TextView;-><init>(Landroid/content/Context;)V
    invoke-virtual {v2, p2}, Landroid/widget/TextView;->setText(Ljava/lang/CharSequence;)V
    const v3, -0x1
    invoke-virtual {v2, v3}, Landroid/widget/TextView;->setTextColor(I)V
    const/high16 v3, 0x41600000
    const/4 v4, 0x0
    invoke-virtual {v2, v4, v3}, Landroid/widget/TextView;->setTextSize(IF)V

    new-instance v5, Landroid/widget/LinearLayout$LayoutParams;
    const/4 v6, 0x0
    const/4 v7, -0x2
    const/high16 v3, 0x3f800000
    invoke-direct {v5, v6, v7, v3}, Landroid/widget/LinearLayout$LayoutParams;-><init>(IIF)V
    invoke-virtual {v0, v2, v5}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V

    new-instance v2, Landroid/widget/Switch;
    invoke-direct {v2, p0}, Landroid/widget/Switch;-><init>(Landroid/content/Context;)V
    new-instance v5, Landroid/widget/LinearLayout$LayoutParams;
    const/4 v6, -0x2
    invoke-direct {v5, v6, v7}, Landroid/widget/LinearLayout$LayoutParams;-><init>(II)V
    invoke-virtual {v0, v2, v5}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V

    new-instance v5, Landroid/widget/LinearLayout$LayoutParams;
    const/4 v6, -0x1
    invoke-direct {v5, v6, v7}, Landroid/widget/LinearLayout$LayoutParams;-><init>(II)V
    const/16 v3, 0x8
    iput v3, v5, Landroid/widget/LinearLayout$LayoutParams;->bottomMargin:I
    invoke-virtual {p1, v0, v5}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V
    return-void
.end method

.method public toggleOverlay()V
    .registers 3
    iget-object v0, p0, Lcom/sekironative/port/CheatsOverlayService;->panel:Landroid/widget/LinearLayout;
    if-eqz v0, :done
    invoke-virtual {v0}, Landroid/view/View;->getVisibility()I
    move-result v1
    if-nez v1, :show
    const/16 v1, 0x8
    invoke-virtual {v0, v1}, Landroid/view/View;->setVisibility(I)V
    goto :done
    :show
    const/4 v1, 0x0
    invoke-virtual {v0, v1}, Landroid/view/View;->setVisibility(I)V
    :done
    return-void
.end method

.method public onDestroy()V
    .registers 3
    invoke-super {p0}, Landroid/app/Service;->onDestroy()V
    iget-object v1, p0, Lcom/sekironative/port/CheatsOverlayService;->windowManager:Landroid/view/WindowManager;
    iget-object v0, p0, Lcom/sekironative/port/CheatsOverlayService;->floatButton:Landroid/widget/Button;
    if-eqz v0, :s1
    invoke-interface {v1, v0}, Landroid/view/WindowManager;->removeView(Landroid/view/View;)V
    :s1
    iget-object v0, p0, Lcom/sekironative/port/CheatsOverlayService;->panel:Landroid/widget/LinearLayout;
    if-eqz v0, :s2
    invoke-interface {v1, v0}, Landroid/view/WindowManager;->removeView(Landroid/view/View;)V
    :s2
    return-void
.end method

.method public onStartCommand(Landroid/content/Intent;II)I
    .registers 5
    const/4 v0, 0x1
    return v0
.end method
