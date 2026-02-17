import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import socket
import threading
import json

# ============================================================================
# CONSTANTES
# ============================================================================

BOARD_SIZE = 8
SQUARE_SIZE = 85
INFO_HEIGHT = 220

COLORS = {
    'primary': '#2563eb',
    'secondary': '#7c3aed',
    'accent': '#f59e0b',
    'success': '#10b981',
    'danger': '#ef4444',
    'dark': '#1e293b',
    'light': '#f8fafc',
    'board_light': '#f0d9b5',
    'board_dark': '#b58863',
    'highlight': '#fff3cd',
    'valid_move': '#84db65',
    'check': '#ff6b6b',
}

PIECE_VALUES = {'pawn': 1, 'knight': 3, 'bishop': 3, 'rook': 5, 'queen': 9, 'king': 100}

PIECE_SYMBOLS = {
    'white_pawn': '♙', 'white_rook': '♖', 'white_knight': '♘',
    'white_bishop': '♗', 'white_queen': '♕', 'white_king': '♔',
    'black_pawn': '♟', 'black_rook': '♜', 'black_knight': '♞',
    'black_bishop': '♝', 'black_queen': '♛', 'black_king': '♚'
}

# ============================================================================
# CLASSE IA
# ============================================================================

class ChessAI:
    def __init__(self, color, difficulty=2):
        self.color = color
        self.difficulty = difficulty
    
    def evaluate_board(self, board):
        score = 0
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                piece = board[row][col]
                if piece:
                    piece_color = piece.split('_')[0]
                    piece_type = piece.split('_')[1]
                    value = PIECE_VALUES.get(piece_type, 0)
                    if piece_color == self.color:
                        score += value
                    else:
                        score -= value
        return score
    
    def get_best_move(self, game):
        valid_moves = game.get_all_valid_moves(self.color)
        if not valid_moves:
            return None
        best_move = None
        best_score = float('-inf')
        for move in valid_moves:
            saved = game.save_state()
            game.make_move_internal(move[0], move[1])
            score = self.minimax(game, self.difficulty, False)
            game.restore_state(saved)
            if score > best_score:
                best_score = score
                best_move = move
        return best_move
    
    def minimax(self, game, depth, maximizing):
        if depth == 0:
            return self.evaluate_board(game.board)
        color = self.color if maximizing else ('black' if self.color == 'white' else 'white')
        moves = game.get_all_valid_moves(color)
        if not moves:
            if game.is_in_check(color):
                return -10000 if maximizing else 10000
            return 0
        if maximizing:
            max_eval = float('-inf')
            for move in moves:
                saved = game.save_state()
                game.make_move_internal(move[0], move[1])
                eval_score = self.minimax(game, depth-1, False)
                game.restore_state(saved)
                max_eval = max(max_eval, eval_score)
            return max_eval
        else:
            min_eval = float('inf')
            for move in moves:
                saved = game.save_state()
                game.make_move_internal(move[0], move[1])
                eval_score = self.minimax(game, depth-1, True)
                game.restore_state(saved)
                min_eval = min(min_eval, eval_score)
            return min_eval

# ============================================================================
# CLASSE CLIENT RÉSEAU
# ============================================================================

class NetworkClient:
    def __init__(self, game_instance):
        self.game = game_instance
        self.socket = None
        self.connected = False
        self.room_code = None
        self.my_color = None
        self.receive_thread = None
    
    def connect(self, host, port):
        try:
            print(f"🔄 Tentative de connexion à {host}:{port}...")
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.settimeout(10)
            self.socket.connect((host, port))
            self.socket.settimeout(None)
            self.connected = True
            print(f"✅ Connecté au serveur!")
            
            self.receive_thread = threading.Thread(target=self.receive_messages, daemon=True)
            self.receive_thread.start()
            return True
        except socket.timeout:
            print("❌ Timeout de connexion")
            return False
        except ConnectionRefusedError:
            print("❌ Connexion refusée")
            return False
        except Exception as e:
            print(f"❌ Erreur de connexion: {e}")
            return False
    
    def send(self, data):
        if self.socket and self.connected:
            try:
                self.socket.send(json.dumps(data).encode('utf-8'))
                return True
            except Exception as e:
                print(f"❌ Erreur envoi: {e}")
                self.connected = False
                return False
        return False
    
    def receive_messages(self):
        while self.connected:
            try:
                data = self.socket.recv(4096)
                if not data:
                    print("⚠️  Déconnecté du serveur")
                    break
                message = json.loads(data.decode('utf-8'))
                # CORRECTION: Utiliser after pour exécuter dans le thread principal
                self.game.root.after(0, lambda m=message: self.game.handle_network_message(m))
            except socket.timeout:
                continue
            except Exception as e:
                print(f"❌ Erreur réception: {e}")
                break
        self.connected = False
    
    def disconnect(self):
        self.connected = False
        if self.socket:
            try:
                self.socket.send(json.dumps({'type': 'leave_room'}).encode('utf-8'))
                self.socket.close()
            except:
                pass

# ============================================================================
# CLASSE PRINCIPALE DU JEU
# ============================================================================

class ChessGame:
    def __init__(self, root, mode='menu', **kwargs):
        self.root = root
        self.root.title("♔ Échecs Online ♚")
        self.root.configure(bg=COLORS['light'])
        self.root.resizable(False, False)
        
        self.mode = mode
        self.room_code = kwargs.get('room_code', None)
        self.server_host = kwargs.get('server_host', 'localhost')
        self.server_port = kwargs.get('server_port', 5555)
        
        self.board = self.init_board()
        self.turn = 'white'
        self.selected_square = None
        self.valid_moves = []
        self.en_passant_target = None
        self.castling_rights = {'white_kingside': True, 'white_queenside': True, 
                                'black_kingside': True, 'black_queenside': True}
        self.scores = {'white': 0, 'black': 0}
        self.captured = {'white': [], 'black': []}
        self.game_over = False
        self.checkmate = False
        self.stalemate = False
        
        self.ai = None
        self.ai_thinking = False
        if mode == 'local' and kwargs.get('vs_ai', False):
            self.ai = ChessAI('black', kwargs.get('difficulty', 2))
        
        # CORRECTION: Initialiser network même en mode menu pour éviter les erreurs
        self.network = None
        self.my_color = 'white' if mode == 'online_host' else 'black'
        
        self.move_history = []
        
        # CORRECTION: Initialiser les attributs UI à None
        self.mode_label = None
        self.status_label = None
        self.score_label = None
        self.captured_label = None
        self.canvas = None
        
        self.create_widgets()
        
        if mode != 'menu':
            self.draw_board()
            self.update_status()
            if mode == 'online_host':
                # CORRECTION: Attendre que l'interface soit prête avant de montrer le code
                self.root.after(1000, self.show_room_code)
    
    def create_widgets(self):
        if self.mode == 'menu':
            self.create_menu()
        else:
            self.create_game_interface()
    
    def create_menu(self):
        main_frame = tk.Frame(self.root, bg=COLORS['light'], padx=50, pady=40)
        main_frame.pack(expand=True)
        
        title_frame = tk.Frame(main_frame, bg=COLORS['primary'], height=100, width=500)
        title_frame.pack(pady=(0, 30))
        title_frame.pack_propagate(False)
        
        title_label = tk.Label(title_frame, text="♔ ÉCHECS ONLINE ♚", 
                              font=("Helvetica", 32, "bold"),
                              bg=COLORS['primary'], fg='white')
        title_label.pack(pady=25)
        
        subtitle = tk.Label(main_frame, text="Jouez en ligne ou en local",
                           font=("Helvetica", 14), bg=COLORS['light'], fg=COLORS['dark'])
        subtitle.pack(pady=(0, 30))
        
        btn_style = {'font': ("Helvetica", 12, "bold"), 'width': 28, 'pady': 12,
                    'relief': tk.FLAT, 'cursor': "hand2"}
        
        tk.Button(main_frame, text="🌐 JOUER EN LIGNE", 
                 bg=COLORS['primary'], fg='white',
                 command=self.show_online_menu, **btn_style).pack(pady=8)
        
        tk.Button(main_frame, text="👥 JOUER EN LOCAL", 
                 bg=COLORS['secondary'], fg='white',
                 command=self.show_local_menu, **btn_style).pack(pady=8)
        
        tk.Button(main_frame, text="📖 AIDE & RÈGLES", 
                 bg=COLORS['accent'], fg='white',
                 command=self.show_help, **btn_style).pack(pady=8)
        
        tk.Button(main_frame, text="ℹ️ À PROPOS", 
                 bg=COLORS['dark'], fg='white',
                 command=self.show_about, **btn_style).pack(pady=8)
        
        footer = tk.Label(main_frame, text="v2.0 - Design Moderne",
                         font=("Helvetica", 9), bg=COLORS['light'], fg=COLORS['dark'])
        footer.pack(pady=(30, 0))
    
    def create_game_interface(self):
        self.menu_bar = tk.Menu(self.root, bg=COLORS['dark'], fg='white')
        self.root.config(menu=self.menu_bar)
        
        game_menu = tk.Menu(self.menu_bar, tearoff=0, bg=COLORS['dark'], fg='white')
        self.menu_bar.add_cascade(label="🎮 Jeu", menu=game_menu)
        game_menu.add_command(label="🔄 Nouvelle Partie", command=self.new_game)
        game_menu.add_separator()
        game_menu.add_command(label="🚪 Quitter", command=self.root.quit)
        
        if self.mode.startswith('online'):
            online_menu = tk.Menu(self.menu_bar, tearoff=0, bg=COLORS['dark'], fg='white')
            self.menu_bar.add_cascade(label="🌐 Online", menu=online_menu)
            online_menu.add_command(label="📋 Copier code salle", command=self.copy_room_code)
            online_menu.add_separator()
            online_menu.add_command(label="🔴 Déconnecter", command=self.disconnect)
        
        help_menu = tk.Menu(self.menu_bar, tearoff=0, bg=COLORS['dark'], fg='white')
        self.menu_bar.add_cascade(label="❓ Aide", menu=help_menu)
        help_menu.add_command(label="📖 Comment jouer", command=self.show_help)
        help_menu.add_command(label="ℹ️ À propos", command=self.show_about)
        
        container = tk.Frame(self.root, bg=COLORS['light'])
        container.pack(padx=15, pady=15)
        
        self.info_panel = tk.Frame(container, bg='white', relief=tk.RAISED, bd=2)
        self.info_panel.pack(fill=tk.X, pady=(0, 10))
        
        mode_text = "🌐 Online" if self.mode.startswith('online') else "👥 Local"
        if self.mode == 'online_host':
            mode_text += f" (Hôte - {self.room_code})"
        elif self.mode == 'online_join':
            mode_text += f" (Salle: {self.room_code})"
        
        # CORRECTION: mode_label est maintenant créé ici
        self.mode_label = tk.Label(self.info_panel, text=mode_text,
                                  font=("Helvetica", 12, "bold"),
                                  bg=COLORS['primary'], fg='white',
                                  padx=15, pady=8)
        self.mode_label.pack(fill=tk.X)
        
        self.status_frame = tk.Frame(self.info_panel, bg='white')
        self.status_frame.pack(fill=tk.X, padx=10, pady=5)
        
        self.status_label = tk.Label(self.status_frame, text="",
                                    font=("Helvetica", 14, "bold"),
                                    bg='white', fg=COLORS['dark'])
        self.status_label.pack()
        
        self.score_label = tk.Label(self.status_frame, text="",
                                   font=("Helvetica", 10),
                                   bg='white', fg=COLORS['dark'])
        self.score_label.pack(pady=3)
        
        self.canvas_frame = tk.Frame(container, bg=COLORS['dark'], relief=tk.SOLID, bd=3)
        self.canvas_frame.pack()
        
        self.canvas = tk.Canvas(self.canvas_frame, 
                               width=BOARD_SIZE * SQUARE_SIZE,
                               height=BOARD_SIZE * SQUARE_SIZE,
                               bg=COLORS['light'],
                               highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self.on_click)
        
        self.bottom_panel = tk.Frame(container, bg='white', relief=tk.RAISED, bd=2)
        self.bottom_panel.pack(fill=tk.X, pady=(10, 0))
        
        self.captured_frame = tk.Frame(self.bottom_panel, bg='white')
        self.captured_frame.pack(fill=tk.X, padx=10, pady=5)
        
        tk.Label(self.captured_frame, text="📦 Pièces capturées:",
                font=("Helvetica", 10, "bold"), bg='white').pack(anchor=tk.W)
        
        self.captured_label = tk.Label(self.captured_frame, text="",
                                      font=("Helvetica", 12),
                                      bg='white', justify=tk.LEFT)
        self.captured_label.pack(anchor=tk.W, pady=3)
        
        btn_frame = tk.Frame(self.bottom_panel, bg='white')
        btn_frame.pack(pady=8)
        
        tk.Button(btn_frame, text="🔄 Annuler", command=self.undo_move,
                 bg=COLORS['accent'], fg='white',
                 font=("Helvetica", 10, "bold"),
                 padx=15, pady=5, relief=tk.FLAT,
                 cursor="hand2").pack(side=tk.LEFT, padx=5)
        
        tk.Button(btn_frame, text="🏠 Menu", command=self.back_to_menu,
                 bg=COLORS['secondary'], fg='white',
                 font=("Helvetica", 10, "bold"),
                 padx=15, pady=5, relief=tk.FLAT,
                 cursor="hand2").pack(side=tk.LEFT, padx=5)
    
    def draw_board(self):
        if not self.canvas:
            return
        self.canvas.delete("all")
        
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                color = COLORS['board_light'] if (row + col) % 2 == 0 else COLORS['board_dark']
                x1, y1 = col * SQUARE_SIZE, row * SQUARE_SIZE
                x2, y2 = x1 + SQUARE_SIZE, y1 + SQUARE_SIZE
                self.canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline="")
                
                if col == 0:
                    self.canvas.create_text(x1 + 5, y1 + SQUARE_SIZE//2,
                                          text=str(8-row), font=("Arial", 8),
                                          fill=COLORS['board_dark'] if (row + col) % 2 == 0 else COLORS['board_light'])
                if row == 7:
                    self.canvas.create_text(x1 + SQUARE_SIZE//2, y1 + SQUARE_SIZE - 10,
                                          text=chr(97+col), font=("Arial", 8),
                                          fill=COLORS['board_dark'] if (row + col) % 2 == 0 else COLORS['board_light'])
        
        if self.selected_square:
            row, col = self.selected_square
            x1, y1 = col * SQUARE_SIZE, row * SQUARE_SIZE
            x2, y2 = x1 + SQUARE_SIZE, y1 + SQUARE_SIZE
            self.canvas.create_rectangle(x1, y1, x2, y2, fill=COLORS['highlight'], 
                                        outline=COLORS['accent'], width=3)
        
        for move in self.valid_moves:
            row, col = move
            x = col * SQUARE_SIZE + SQUARE_SIZE // 2
            y = row * SQUARE_SIZE + SQUARE_SIZE // 2
            self.canvas.create_oval(x-10, y-10, x+10, y+10, 
                                   fill=COLORS['valid_move'], outline="")
        
        if self.is_in_check(self.turn):
            king_pos = self.find_king(self.turn)
            if king_pos:
                row, col = king_pos
                x1, y1 = col * SQUARE_SIZE, row * SQUARE_SIZE
                x2, y2 = x1 + SQUARE_SIZE, y1 + SQUARE_SIZE
                self.canvas.create_rectangle(x1, y1, x2, y2, fill="", 
                                            outline=COLORS['check'], width=5)
        
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                piece = self.board[row][col]
                if piece:
                    self.draw_piece(piece, row, col)
    
    def draw_piece(self, piece, row, col):
        if not self.canvas:
            return
        x = col * SQUARE_SIZE + SQUARE_SIZE // 2
        y = row * SQUARE_SIZE + SQUARE_SIZE // 2
        symbol = PIECE_SYMBOLS.get(piece, '')
        color = 'white' if piece.startswith('white') else 'black'
        
        self.canvas.create_text(x+2, y+2, text=symbol, 
                               font=("Segoe UI Symbol", SQUARE_SIZE - 20, "bold"),
                               fill='gray')
        
        self.canvas.create_text(x, y, text=symbol,
                               font=("Segoe UI Symbol", SQUARE_SIZE - 20, "bold"),
                               fill=color)
    
    def update_status(self):
        if not self.status_label:
            return
        
        if self.mode.startswith('online') and self.ai_thinking:
            status = "🤖 Adversaire réfléchit..."
            self.status_label.config(fg=COLORS['primary'])
        elif self.checkmate:
            winner = "Noirs" if self.turn == 'white' else "Blancs"
            status = f"🏆 ÉCHEC ET MAT! {winner} gagnent!"
            self.status_label.config(fg=COLORS['danger'])
        elif self.stalemate:
            status = "🤝 PAT - Match nul!"
            self.status_label.config(fg='gray')
        elif self.is_in_check(self.turn):
            status = f"⚠️ ÉCHEC! Tour: {'♔ Blancs' if self.turn == 'white' else '♚ Noirs'}"
            self.status_label.config(fg=COLORS['danger'])
        else:
            status = f"Tour: {'♔ Blancs' if self.turn == 'white' else '♚ Noirs'}"
            self.status_label.config(fg=COLORS['dark'])
        
        self.status_label.config(text=status)
        
        if self.score_label:
            score_text = f"Score - Blancs: {self.scores['white']} pts | Noirs: {self.scores['black']} pts"
            self.score_label.config(text=score_text)
        
        if self.captured_label:
            cap_text = ""
            if self.captured['white']:
                caps = [PIECE_SYMBOLS[f'white_{p}'] for p in self.captured['white'][-8:]]
                cap_text += f"Blancs: {' '.join(caps)}\n"
            if self.captured['black']:
                caps = [PIECE_SYMBOLS[f'black_{p}'] for p in self.captured['black'][-8:]]
                cap_text += f"Noirs: {' '.join(caps)}"
            self.captured_label.config(text=cap_text)
    
    def show_online_menu(self):
        online_window = tk.Toplevel(self.root)
        online_window.title("🌐 Jouer en ligne")
        online_window.geometry("450x350")
        online_window.resizable(False, False)
        online_window.configure(bg=COLORS['light'])
        self.center_window(online_window, 450, 350)
        
        title = tk.Label(online_window, text="🌐 JOUER EN LIGNE",
                        font=("Helvetica", 20, "bold"),
                        bg=COLORS['primary'], fg='white',
                        padx=20, pady=15)
        title.pack(fill=tk.X)
        
        content = tk.Frame(online_window, bg=COLORS['light'], padx=30, pady=20)
        content.pack(fill=tk.BOTH, expand=True)
        
        btn_style = {'font': ("Helvetica", 11, "bold"), 'width': 25, 'pady': 10,
                    'relief': tk.FLAT, 'cursor': "hand2"}
        
        tk.Button(content, text="🏠 Créer une salle",
                 bg=COLORS['success'], fg='white',
                 command=lambda: self.start_online_host(online_window),
                 **btn_style).pack(pady=8)
        
        tk.Button(content, text="🔗 Rejoindre une salle",
                 bg=COLORS['accent'], fg='white',
                 command=lambda: self.show_join_dialog(online_window),
                 **btn_style).pack(pady=8)
        
        info = tk.Label(content, 
                       text="💡 Pour jouer en ligne:\n1. Un joueur crée une salle\n2. L'autre rejoint avec le code\n3. La partie commence automatiquement",
                       font=("Helvetica", 9), bg=COLORS['light'], 
                       justify=tk.LEFT, anchor=tk.W)
        info.pack(pady=(20, 0))
        
        tk.Button(content, text="❌ Annuler", command=online_window.destroy,
                 bg='gray', fg='white', **btn_style).pack(pady=10)
    
    def show_join_dialog(self, parent):
        dialog = tk.Toplevel(parent)
        dialog.title("Rejoindre une salle")
        dialog.geometry("400x200")
        dialog.resizable(False, False)
        dialog.transient(parent)
        dialog.grab_set()
        self.center_window(dialog, 400, 200)
        
        tk.Label(dialog, text="Entrez le code de la salle:", 
                font=("Helvetica", 12), bg=COLORS['light']).pack(pady=15)
        
        code_var = tk.StringVar()
        entry = tk.Entry(dialog, textvariable=code_var, 
                        font=("Helvetica", 14, "bold"),
                        justify='center', width=10)
        entry.pack(pady=10)
        entry.focus()
        
        def on_join():
            code = code_var.get().strip().upper()
            if len(code) == 6:
                dialog.destroy()
                parent.destroy()
                self.start_online_join(code)
            else:
                messagebox.showwarning("Erreur", "Le code doit contenir 6 caractères!")
        
        entry.bind('<Return>', lambda e: on_join())
        
        btn_frame = tk.Frame(dialog, bg=COLORS['light'])
        btn_frame.pack(pady=15)
        
        tk.Button(btn_frame, text="Annuler", command=dialog.destroy,
                 width=10, bg='gray', fg='white').pack(side=tk.LEFT, padx=5)
        
        tk.Button(btn_frame, text="Rejoindre", command=on_join,
                 bg=COLORS['primary'], fg='white',
                 width=10).pack(side=tk.LEFT, padx=5)
    
    def show_local_menu(self):
        local_window = tk.Toplevel(self.root)
        local_window.title("👥 Jouer en local")
        local_window.geometry("450x400")
        local_window.resizable(False, False)
        local_window.configure(bg=COLORS['light'])
        self.center_window(local_window, 450, 400)
        
        title = tk.Label(local_window, text="👥 JOUER EN LOCAL",
                        font=("Helvetica", 20, "bold"),
                        bg=COLORS['secondary'], fg='white',
                        padx=20, pady=15)
        title.pack(fill=tk.X)
        
        content = tk.Frame(local_window, bg=COLORS['light'], padx=30, pady=20)
        content.pack(fill=tk.BOTH, expand=True)
        
        tk.Label(content, text="Mode de jeu:",
                font=("Helvetica", 12, "bold"),
                bg=COLORS['light']).pack(pady=(10, 5))
        
        self.local_mode = tk.StringVar(value='2players')
        tk.Radiobutton(content, text="👥 2 Joueurs (même écran)",
                      variable=self.local_mode, value='2players',
                      font=("Helvetica", 11), bg=COLORS['light'],
                      anchor=tk.W).pack(fill=tk.X, pady=3)
        
        tk.Radiobutton(content, text="🤖 Contre l'IA",
                      variable=self.local_mode, value='ai',
                      font=("Helvetica", 11), bg=COLORS['light'],
                      anchor=tk.W).pack(fill=tk.X, pady=3)
        
        tk.Label(content, text="Difficulté IA:",
                font=("Helvetica", 12, "bold"),
                bg=COLORS['light']).pack(pady=(15, 5))
        
        self.difficulty = tk.StringVar(value='2')
        diff_frame = tk.Frame(content, bg=COLORS['light'])
        diff_frame.pack(fill=tk.X)
        for i in [1, 2, 3, 4]:
            tk.Radiobutton(diff_frame, text=f"Niveau {i}",
                          variable=self.difficulty, value=str(i),
                          font=("Helvetica", 10), bg=COLORS['light']).pack(side=tk.LEFT, padx=8)
        
        btn_style = {'font': ("Helvetica", 11, "bold"), 'width': 20, 'pady': 8,
                    'relief': tk.FLAT, 'cursor': "hand2"}
        
        tk.Button(content, text="🎮 COMMENCER",
                 bg=COLORS['success'], fg='white',
                 command=lambda: self.start_local_game(local_window),
                 **btn_style).pack(pady=20)
        
        tk.Button(content, text="❌ Annuler", command=local_window.destroy,
                 bg='gray', fg='white', **btn_style).pack()
    
    def start_local_game(self, parent):
        parent.destroy()
        self.root.destroy()
        new_root = tk.Tk()
        mode = 'local'
        kwargs = {'vs_ai': self.local_mode.get() == 'ai',
                 'difficulty': int(self.difficulty.get())}
        ChessGame(new_root, mode=mode, **kwargs)
        new_root.mainloop()
    
    def start_online_host(self, parent):
        parent.destroy()
        
        test_socket = None
        try:
            test_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            test_socket.settimeout(5)
            test_socket.connect((self.server_host, self.server_port))
            test_socket.close()
            print("✅ Serveur accessible")
        except Exception as e:
            messagebox.showerror("Erreur de connexion",
                f"Impossible de se connecter au serveur!\n\n"
                f"Vérifiez que:\n"
                f"1. Le serveur est démarré (python server.py)\n"
                f"2. L'adresse est correcte\n"
                f"3. Le port 5555 est ouvert\n\n"
                f"Erreur: {str(e)}")
            return
        
        self.network = NetworkClient(self)
        
        if not self.network.connect(self.server_host, self.server_port):
            messagebox.showerror("Échec de connexion",
                "Impossible de se connecter au serveur.\n\n"
                "Assurez-vous que le serveur est démarré:\n"
                "python server.py")
            return
        
        self.network.send({'type': 'create_room'})
    
    def start_online_join(self, room_code):
        if not room_code or len(room_code) != 6:
            messagebox.showerror("Erreur", "Le code de salle doit contenir 6 caractères!")
            return
        
        try:
            test_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            test_socket.settimeout(5)
            test_socket.connect((self.server_host, self.server_port))
            test_socket.close()
        except Exception as e:
            messagebox.showerror("Erreur de connexion",
                f"Impossible de se connecter au serveur!\n\nErreur: {str(e)}")
            return
        
        self.network = NetworkClient(self)
        
        if not self.network.connect(self.server_host, self.server_port):
            messagebox.showerror("Échec", "Impossible de se connecter au serveur!")
            return
        
        self.network.send({'type': 'join_room', 'room_code': room_code.upper()})
    
    def show_room_code(self):
        if self.room_code:
            messagebox.showinfo("Salle créée", 
                f"🏠 Votre code de salle:\n\n"
                f"  {self.room_code}\n\n"
                f"Partagez ce code avec votre ami\n"
                f"pour qu'il rejoigne la partie!")
    
    def copy_room_code(self):
        if self.room_code:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.room_code)
            messagebox.showinfo("Copié", "Code de salle copié dans le presse-papier!")
    
    def disconnect(self):
        if self.network:
            self.network.send({'type': 'leave_room'})
            self.network.disconnect()
        self.back_to_menu()
    
    def back_to_menu(self):
        self.root.destroy()
        new_root = tk.Tk()
        ChessGame(new_root, mode='menu')
        new_root.mainloop()
    
    def new_game(self):
        if messagebox.askyesno("Nouvelle partie", "Voulez-vous vraiment recommencer?"):
            self.board = self.init_board()
            self.turn = 'white'
            self.selected_square = None
            self.valid_moves = []
            self.scores = {'white': 0, 'black': 0}
            self.captured = {'white': [], 'black': []}
            self.game_over = False
            self.checkmate = False
            self.stalemate = False
            self.move_history = []
            self.draw_board()
            self.update_status()
    
    def undo_move(self):
        messagebox.showinfo("Info", "Fonction à implémenter - nécessite un historique")
    
    def handle_network_message(self, message):
        """CORRECTION: Ajout de vérifications pour éviter les erreurs"""
        msg_type = message.get('type')
        print(f"📨 Message reçu: {msg_type}")
        
        try:
            if msg_type == 'room_created':
                self.room_code = message.get('room_code')
                self.my_color = message.get('color')
                if self.mode_label:
                    self.mode_label.config(text=f"🌐 Online - Hôte - Salle: {self.room_code}")
                messagebox.showinfo("✅ Salle créée!",
                    f"Votre salle: {self.room_code}\n\n"
                    f"Vous jouez: {'♔ Blancs' if self.my_color == 'white' else '♚ Noirs'}\n\n"
                    f"Partagez ce code avec votre ami!")
                
            elif msg_type == 'game_started':
                self.room_code = message.get('room_code')
                self.my_color = message.get('your_color')
                if self.mode_label:
                    self.mode_label.config(text=f"🌐 Online - Salle: {self.room_code}")
                messagebox.showinfo("🎮 Partie commencée!",
                    f"Salle: {self.room_code}\n"
                    f"Vous jouez: {'♔ Blancs' if self.my_color == 'white' else '♚ Noirs'}\n\n"
                    f"Bonne partie!")
                
            elif msg_type == 'make_move':
                start = message.get('start')
                end = message.get('end')
                if start and end:
                    self.make_move((start[0], start[1]), (end[0], end[1]), network_move=True)
                
            elif msg_type == 'opponent_left':
                messagebox.showwarning("⚠️ Déconnexion", "Votre adversaire a quitté la partie")
                self.disconnect()
                
            elif msg_type == 'error':
                error_msg = message.get('message', 'Erreur inconnue')
                messagebox.showerror("❌ Erreur", error_msg)
        except Exception as e:
            print(f"❌ Erreur dans handle_network_message: {e}")
    
    def on_click(self, event):
        if self.game_over:
            return
        
        if self.mode.startswith('online'):
            if self.turn != self.my_color:
                return
        
        if self.ai_thinking:
            return
        
        x, y = event.x, event.y
        if y >= BOARD_SIZE * SQUARE_SIZE:
            return
        
        col = x // SQUARE_SIZE
        row = y // SQUARE_SIZE
        
        if self.selected_square:
            start_row, start_col = self.selected_square
            if (row, col) in self.valid_moves:
                self.move_history.append((start_row, start_col, row, col))
                self.make_move((start_row, start_col), (row, col))
                self.selected_square = None
                self.valid_moves = []
                
                if self.mode.startswith('online') and self.network:
                    self.network.send({
                        'type': 'make_move',
                        'start': [start_row, start_col],
                        'end': [row, col]
                    })
                
                if self.mode == 'local' and self.ai and not self.game_over:
                    self.ai_thinking = True
                    self.update_status()
                    self.root.after(500, self.ai_move)
            else:
                piece = self.board[row][col]
                if piece and piece.split('_')[0] == self.turn:
                    self.selected_square = (row, col)
                    self.valid_moves = self.get_valid_moves(row, col)
                else:
                    self.selected_square = None
                    self.valid_moves = []
        else:
            piece = self.board[row][col]
            if piece and piece.split('_')[0] == self.turn:
                self.selected_square = (row, col)
                self.valid_moves = self.get_valid_moves(row, col)
        
        self.draw_board()
        self.update_status()
    
    def make_move(self, start, end, network_move=False):
        start_row, start_col = start
        end_row, end_col = end
        piece = self.board[start_row][start_col]
        piece_type = piece.split('_')[1]
        captured = self.board[end_row][end_col]
        
        if not network_move:
            temp_board = [r[:] for r in self.board]
            temp_board[end_row][end_col] = temp_board[start_row][start_col]
            temp_board[start_row][start_col] = ''
            if self.is_in_check_temp(temp_board, self.turn):
                messagebox.showwarning("Invalide", "Ce mouvement met votre roi en échec!")
                if self.move_history:
                    self.move_history.pop()
                return
        
        if captured:
            cap_type = captured.split('_')[1]
            cap_color = captured.split('_')[0]
            self.scores[self.turn] += PIECE_VALUES.get(cap_type, 0)
            self.captured[cap_color].append(cap_type)
        
        if piece_type == 'pawn' and self.en_passant_target == (end_row, end_col):
            self.board[start_row][end_col] = ''
        
        self.board[end_row][end_col] = piece
        self.board[start_row][start_col] = ''
        
        self.en_passant_target = None
        if piece_type == 'pawn' and abs(end_row - start_row) == 2:
            self.en_passant_target = (start_row + (end_row - start_row) // 2, start_col)
        
        if piece_type == 'king' and abs(end_col - start_col) == 2:
            if end_col == 6:
                self.board[end_row][5] = self.board[end_row][7]
                self.board[end_row][7] = ''
            elif end_col == 2:
                self.board[end_row][3] = self.board[end_row][0]
                self.board[end_row][0] = ''
        
        if piece_type == 'king':
            if self.turn == 'white':
                self.castling_rights['white_kingside'] = False
                self.castling_rights['white_queenside'] = False
            else:
                self.castling_rights['black_kingside'] = False
                self.castling_rights['black_queenside'] = False
        
        if piece_type == 'rook':
            if start_row == 7 and start_col == 0:
                self.castling_rights['white_queenside'] = False
            elif start_row == 7 and start_col == 7:
                self.castling_rights['white_kingside'] = False
            elif start_row == 0 and start_col == 0:
                self.castling_rights['black_queenside'] = False
            elif start_row == 0 and start_col == 7:
                self.castling_rights['black_kingside'] = False
        
        if piece_type == 'pawn':
            if (self.turn == 'white' and end_row == 0) or (self.turn == 'black' and end_row == 7):
                self.board[end_row][end_col] = f"{self.turn}_queen"
        
        self.turn = 'black' if self.turn == 'white' else 'white'
        
        if self.is_checkmate(self.turn):
            self.checkmate = True
            self.game_over = True
            winner = "Blancs" if self.turn == 'black' else "Noirs"
            messagebox.showinfo("Terminé", f"🏆 ÉCHEC ET MAT!\n{winner} gagnent!")
        elif self.is_stalemate(self.turn):
            self.stalemate = True
            self.game_over = True
            messagebox.showinfo("Terminé", "🤝 PAT - Match nul!")
    
    def make_move_internal(self, start, end):
        self.make_move(start, end)
    
    def ai_move(self):
        if self.game_over:
            return
        best_move = self.ai.get_best_move(self)
        if best_move:
            self.make_move(best_move[0], best_move[1])
        self.ai_thinking = False
        self.draw_board()
        self.update_status()
    
    def get_valid_moves(self, row, col):
        piece = self.board[row][col]
        if not piece:
            return []
        
        moves = []
        piece_type = piece.split('_')[1]
        
        if piece_type == 'pawn':
            moves = self.get_pawn_moves(row, col, piece)
        elif piece_type == 'rook':
            moves = self.get_rook_moves(row, col)
        elif piece_type == 'knight':
            moves = self.get_knight_moves(row, col)
        elif piece_type == 'bishop':
            moves = self.get_bishop_moves(row, col)
        elif piece_type == 'queen':
            moves = self.get_queen_moves(row, col)
        elif piece_type == 'king':
            moves = self.get_king_moves(row, col)
        
        valid = []
        for move in moves:
            temp_board = [r[:] for r in self.board]
            temp_board[move[0]][move[1]] = temp_board[row][col]
            temp_board[row][col] = ''
            if not self.is_in_check_temp(temp_board, self.turn):
                valid.append(move)
        
        return valid
    
    def get_all_valid_moves(self, color):
        moves = []
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                piece = self.board[row][col]
                if piece and piece.split('_')[0] == color:
                    temp_turn = self.turn
                    self.turn = color
                    valid = self.get_valid_moves(row, col)
                    self.turn = temp_turn
                    for m in valid:
                        moves.append(((row, col), m))
        return moves
    
    def init_board(self):
        board = [['' for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]
        for col in range(BOARD_SIZE):
            board[1][col] = 'black_pawn'
            board[6][col] = 'white_pawn'
        pieces = ['rook', 'knight', 'bishop', 'queen', 'king', 'bishop', 'knight', 'rook']
        for col, p in enumerate(pieces):
            board[0][col] = f'black_{p}'
            board[7][col] = f'white_{p}'
        return board
    
    def get_pawn_moves(self, row, col, piece):
        moves = []
        color = piece.split('_')[0]
        direction = -1 if color == 'white' else 1
        start_row = 6 if color == 'white' else 1
        new_row = row + direction
        if 0 <= new_row < BOARD_SIZE and not self.board[new_row][col]:
            moves.append((new_row, col))
            if row == start_row:
                new_row2 = row + 2 * direction
                if not self.board[new_row2][col]:
                    moves.append((new_row2, col))
        for dc in [-1, 1]:
            new_col = col + dc
            new_row = row + direction
            if 0 <= new_row < BOARD_SIZE and 0 <= new_col < BOARD_SIZE:
                target = self.board[new_row][new_col]
                if target and target.split('_')[0] != color:
                    moves.append((new_row, new_col))
                if self.en_passant_target == (new_row, new_col):
                    moves.append((new_row, new_col))
        return moves
    
    def get_rook_moves(self, row, col):
        moves = []
        color = self.board[row][col].split('_')[0]
        for dr, dc in [(-1,0), (1,0), (0,-1), (0,1)]:
            r, c = row + dr, col + dc
            while 0 <= r < BOARD_SIZE and 0 <= c < BOARD_SIZE:
                target = self.board[r][c]
                if not target:
                    moves.append((r, c))
                elif target.split('_')[0] != color:
                    moves.append((r, c))
                    break
                else:
                    break
                r += dr
                c += dc
        return moves
    
    def get_knight_moves(self, row, col):
        moves = []
        color = self.board[row][col].split('_')[0]
        for dr, dc in [(-2,-1), (-2,1), (-1,-2), (-1,2), (1,-2), (1,2), (2,-1), (2,1)]:
            r, c = row + dr, col + dc
            if 0 <= r < BOARD_SIZE and 0 <= c < BOARD_SIZE:
                target = self.board[r][c]
                if not target or target.split('_')[0] != color:
                    moves.append((r, c))
        return moves
    
    def get_bishop_moves(self, row, col):
        moves = []
        color = self.board[row][col].split('_')[0]
        for dr, dc in [(-1,-1), (-1,1), (1,-1), (1,1)]:
            r, c = row + dr, col + dc
            while 0 <= r < BOARD_SIZE and 0 <= c < BOARD_SIZE:
                target = self.board[r][c]
                if not target:
                    moves.append((r, c))
                elif target.split('_')[0] != color:
                    moves.append((r, c))
                    break
                else:
                    break
                r += dr
                c += dc
        return moves
    
    def get_queen_moves(self, row, col):
        return self.get_rook_moves(row, col) + self.get_bishop_moves(row, col)
    
    def get_king_moves(self, row, col):
        moves = []
        color = self.board[row][col].split('_')[0]
        for dr in [-1, 0, 1]:
            for dc in [-1, 0, 1]:
                if dr == 0 and dc == 0:
                    continue
                r, c = row + dr, col + dc
                if 0 <= r < BOARD_SIZE and 0 <= c < BOARD_SIZE:
                    target = self.board[r][c]
                    if not target or target.split('_')[0] != color:
                        moves.append((r, c))
        if self.castling_rights.get(f'{color}_kingside'):
            if not self.board[row][5] and not self.board[row][6]:
                if not self.is_square_attacked((row, 5), color) and not self.is_square_attacked((row, 6), color):
                    moves.append((row, 6))
        if self.castling_rights.get(f'{color}_queenside'):
            if not self.board[row][1] and not self.board[row][2] and not self.board[row][3]:
                if not self.is_square_attacked((row, 3), color) and not self.is_square_attacked((row, 2), color):
                    moves.append((row, 2))
        return moves
    
    def is_in_check(self, color):
        king_pos = self.find_king(color)
        if not king_pos:
            return False
        return self.is_square_attacked(king_pos, color)
    
    def is_in_check_temp(self, board, color):
        king_pos = None
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                if board[row][col] == f"{color}_king":
                    king_pos = (row, col)
                    break
        if not king_pos:
            return False
        opponent = 'black' if color == 'white' else 'white'
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                piece = board[row][col]
                if piece and piece.split('_')[0] == opponent:
                    if self.can_attack(board, (row, col), king_pos, piece):
                        return True
        return False
    
    def is_square_attacked(self, square, color):
        opponent = 'black' if color == 'white' else 'white'
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                piece = self.board[row][col]
                if piece and piece.split('_')[0] == opponent:
                    if self.can_attack(self.board, (row, col), square, piece):
                        return True
        return False
    
    def can_attack(self, board, start, end, piece):
        piece_type = piece.split('_')[1]
        if piece_type == 'pawn':
            color = piece.split('_')[0]
            direction = -1 if color == 'white' else 1
            return end[0] == start[0] + direction and abs(end[1] - start[1]) == 1
        elif piece_type == 'rook':
            if start[0] != end[0] and start[1] != end[1]:
                return False
            if start[0] == end[0]:
                step = 1 if end[1] > start[1] else -1
                for c in range(start[1] + step, end[1], step):
                    if board[start[0]][c]:
                        return False
            else:
                step = 1 if end[0] > start[0] else -1
                for r in range(start[0] + step, end[0], step):
                    if board[r][start[1]]:
                        return False
            return True
        elif piece_type == 'knight':
            dr = abs(end[0] - start[0])
            dc = abs(end[1] - start[1])
            return (dr == 2 and dc == 1) or (dr == 1 and dc == 2)
        elif piece_type == 'bishop':
            if abs(end[0] - start[0]) != abs(end[1] - start[1]):
                return False
            dr = 1 if end[0] > start[0] else -1
            dc = 1 if end[1] > start[1] else -1
            r, c = start[0] + dr, start[1] + dc
            while r != end[0] and c != end[1]:
                if board[r][c]:
                    return False
                r += dr
                c += dc
            return True
        elif piece_type == 'queen':
            return self.can_attack_rook(board, start, end) or self.can_attack_bishop(board, start, end)
        elif piece_type == 'king':
            return abs(end[0] - start[0]) <= 1 and abs(end[1] - start[1]) <= 1
        return False
    
    def can_attack_rook(self, board, start, end):
        if start[0] != end[0] and start[1] != end[1]:
            return False
        if start[0] == end[0]:
            step = 1 if end[1] > start[1] else -1
            for c in range(start[1] + step, end[1], step):
                if board[start[0]][c]:
                    return False
        else:
            step = 1 if end[0] > start[0] else -1
            for r in range(start[0] + step, end[0], step):
                if board[r][start[1]]:
                    return False
        return True
    
    def can_attack_bishop(self, board, start, end):
        if abs(end[0] - start[0]) != abs(end[1] - start[1]):
            return False
        dr = 1 if end[0] > start[0] else -1
        dc = 1 if end[1] > start[1] else -1
        r, c = start[0] + dr, start[1] + dc
        while r != end[0] and c != end[1]:
            if board[r][c]:
                return False
            r += dr
            c += dc
        return True
    
    def find_king(self, color):
        for row in range(BOARD_SIZE):
            for col in range(BOARD_SIZE):
                if self.board[row][col] == f"{color}_king":
                    return (row, col)
        return None
    
    def is_checkmate(self, color):
        if not self.is_in_check(color):
            return False
        return len(self.get_all_valid_moves(color)) == 0
    
    def is_stalemate(self, color):
        if self.is_in_check(color):
            return False
        return len(self.get_all_valid_moves(color)) == 0
    
    def save_state(self):
        return {'board': [r[:] for r in self.board], 'turn': self.turn, 
                'en_passant': self.en_passant_target, 'castling': self.castling_rights.copy()}
    
    def restore_state(self, state):
        self.board = [r[:] for r in state['board']]
        self.turn = state['turn']
        self.en_passant_target = state['en_passant']
        self.castling_rights = state['castling'].copy()
    
    def center_window(self, window, width, height):
        screen_width = window.winfo_screenwidth()
        screen_height = window.winfo_screenheight()
        x = (screen_width - width) // 2
        y = (screen_height - height) // 2
        window.geometry(f"{width}x{height}+{x}+{y}")
    
    def show_help(self):
        messagebox.showinfo("Aide", "📖 Comment jouer:\n\n"
                           "1. Cliquez sur une pièce pour la sélectionner\n"
                           "2. Les coups valides apparaissent en vert\n"
                           "3. Cliquez sur une case verte pour déplacer\n"
                           "4. But: Mettre le roi adverse en échec et mat!\n\n"
                           "🌐 Online: Créez ou rejoignez une salle pour jouer à distance")
    
    def show_about(self):
        messagebox.showinfo("À propos", "♔ Échecs Online v2.0\n\n"
                           "🎮 Jeu d'échecs complet avec:\n"
                           "• Mode local (2 joueurs ou vs IA)\n"
                           "• Mode online (jouez avec des amis)\n"
                           "• Design moderne et intuitif\n"
                           "• Toutes les règles officielles\n\n"
                           "Développé avec ❤️ en Python")

# ============================================================================
# LANCEMENT
# ============================================================================

if __name__ == "__main__":
    root = tk.Tk()
    game = ChessGame(root, mode='menu')
    root.mainloop()