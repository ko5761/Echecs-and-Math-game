import socket
import threading
import json
import random
import string
from datetime import datetime

class ChessServer:
    def __init__(self, host='0.0.0.0', port=5555):
        self.host = host
        self.port = port
        self.rooms = {}
        self.clients = {}
        self.server_socket = None
        self.running = False
        
    def generate_room_code(self):
        return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    
    def start(self):
        try:
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(5)
            self.running = True
            
            print("=" * 60)
            print("♔ SERVEUR ÉCHECS ONLINE ♚")
            print("=" * 60)
            print(f"✅ Serveur démarré sur {self.host}:{self.port}")
            print("🎮 En attente de connexions...")
            print("Appuyez sur Ctrl+C pour arrêter")
            print("=" * 60 + "\n")
            
            while self.running:
                client_socket, address = self.server_socket.accept()
                print(f"👤 Nouvelle connexion: {address[0]}:{address[1]}")
                
                client_thread = threading.Thread(
                    target=self.handle_client,
                    args=(client_socket, address),
                    daemon=True
                )
                client_thread.start()
                
        except Exception as e:
            print(f"❌ Erreur serveur: {e}")
        finally:
            self.shutdown()
    
    def handle_client(self, client_socket, address):
        client_info = {
            'room': None, 
            'color': None, 
            'address': address,
            'username': f"Player_{address[1]}"
        }
        self.clients[client_socket] = client_info
        
        try:
            client_socket.settimeout(300)
            
            while self.running:
                try:
                    data = client_socket.recv(4096)
                    if not data:
                        break
                    
                    message = json.loads(data.decode('utf-8'))
                    print(f"📩 Reçu de {address}: {message.get('type')}")
                    self.process_message(client_socket, message)
                    
                except socket.timeout:
                    print(f"⏰ Timeout client {address}")
                    break
                except json.JSONDecodeError:
                    print(f"❌ Erreur JSON de {address}")
                    continue
                except Exception as e:
                    print(f"❌ Erreur avec {address}: {e}")
                    break
                    
        except Exception as e:
            print(f"❌ Erreur dans handle_client {address}: {e}")
        finally:
            print(f"👋 Déconnexion: {address}")
            self.disconnect_client(client_socket)
    
    def process_message(self, client_socket, message):
        msg_type = message.get('type')
        
        try:
            if msg_type == 'create_room':
                self.create_room(client_socket)
            elif msg_type == 'join_room':
                room_code = message.get('room_code', '').upper()
                self.join_room(client_socket, room_code)
            elif msg_type == 'make_move':
                self.broadcast_move(client_socket, message)
            elif msg_type == 'chat':
                self.broadcast_chat(client_socket, message)
            elif msg_type == 'leave_room':
                self.leave_room(client_socket)
            elif msg_type == 'ping':
                client_socket.send(json.dumps({'type': 'pong'}).encode('utf-8'))
        except Exception as e:
            print(f"❌ Erreur process_message: {e}")
            error_msg = {'type': 'error', 'message': str(e)}
            try:
                client_socket.send(json.dumps(error_msg).encode('utf-8'))
            except:
                pass
    
    def create_room(self, client_socket):
        try:
            room_code = self.generate_room_code()
            while room_code in self.rooms:
                room_code = self.generate_room_code()
            
            self.rooms[room_code] = {
                'players': [client_socket],
                'board': None,
                'turn': 'white',
                'created': datetime.now().isoformat(),
                'host': client_socket
            }
            
            self.clients[client_socket]['room'] = room_code
            self.clients[client_socket]['color'] = 'white'
            
            response = {
                'type': 'room_created',
                'room_code': room_code,
                'color': 'white',
                'message': f"Salle {room_code} créée avec succès!"
            }
            
            client_socket.send(json.dumps(response).encode('utf-8'))
            print(f"🏠 Salle {room_code} créée par {client_socket.getpeername()}")
            
        except Exception as e:
            print(f"❌ Erreur create_room: {e}")
            error_msg = {'type': 'error', 'message': f"Erreur création salle: {str(e)}"}
            client_socket.send(json.dumps(error_msg).encode('utf-8'))
    
    def join_room(self, client_socket, room_code):
        try:
            if not room_code or len(room_code) != 6:
                response = {'type': 'error', 'message': 'Code de salle invalide (6 caractères requis)'}
                client_socket.send(json.dumps(response).encode('utf-8'))
                return
            
            room_code = room_code.upper()
            
            if room_code not in self.rooms:
                response = {'type': 'error', 'message': f'Salle {room_code} introuvable!'}
                client_socket.send(json.dumps(response).encode('utf-8'))
                print(f"❌ Salle {room_code} introuvable")
                return
            
            room = self.rooms[room_code]
            
            if len(room['players']) >= 2:
                response = {'type': 'error', 'message': 'Salle complète (2 joueurs max)'}
                client_socket.send(json.dumps(response).encode('utf-8'))
                print(f"❌ Salle {room_code} complète")
                return
            
            room['players'].append(client_socket)
            self.clients[client_socket]['room'] = room_code
            self.clients[client_socket]['color'] = 'black'
            
            for i, player in enumerate(room['players']):
                color = 'white' if i == 0 else 'black'
                response = {
                    'type': 'game_started',
                    'room_code': room_code,
                    'your_color': color,
                    'players': len(room['players']),
                    'message': 'Partie commencée!'
                }
                try:
                    player.send(json.dumps(response).encode('utf-8'))
                except Exception as e:
                    print(f"❌ Erreur envoi game_started: {e}")
            
            print(f"✅ Joueur rejoint la salle {room_code} ({len(room['players'])}/2)")
            
        except Exception as e:
            print(f"❌ Erreur join_room: {e}")
            error_msg = {'type': 'error', 'message': f"Erreur rejoint salle: {str(e)}"}
            try:
                client_socket.send(json.dumps(error_msg).encode('utf-8'))
            except:
                pass
    
    def broadcast_move(self, client_socket, message):
        room_code = self.clients.get(client_socket, {}).get('room')
        if not room_code or room_code not in self.rooms:
            return
        
        room = self.rooms[room_code]
        for player in room['players']:
            if player != client_socket:
                try:
                    player.send(json.dumps(message).encode('utf-8'))
                except Exception as e:
                    print(f"❌ Erreur broadcast_move: {e}")
    
    def broadcast_chat(self, client_socket, message):
        room_code = self.clients.get(client_socket, {}).get('room')
        if not room_code or room_code not in self.rooms:
            return
        
        room = self.rooms[room_code]
        chat_message = {
            'type': 'chat',
            'from': self.clients[client_socket]['username'],
            'message': message.get('message', '')
        }
        
        for player in room['players']:
            if player != client_socket:
                try:
                    player.send(json.dumps(chat_message).encode('utf-8'))
                except:
                    pass
    
    def leave_room(self, client_socket):
        client_info = self.clients.get(client_socket)
        if not client_info:
            return
        
        room_code = client_info.get('room')
        if room_code and room_code in self.rooms:
            room = self.rooms[room_code]
            
            if client_socket in room['players']:
                room['players'].remove(client_socket)
                
                for player in room['players'][:]:
                    try:
                        response = {
                            'type': 'opponent_left',
                            'message': 'Votre adversaire a quitté la partie'
                        }
                        player.send(json.dumps(response).encode('utf-8'))
                    except:
                        pass
                
                if len(room['players']) == 0:
                    del self.rooms[room_code]
                    print(f"🗑️ Salle {room_code} supprimée")
        
        client_info['room'] = None
        client_info['color'] = None
    
    def disconnect_client(self, client_socket):
        try:
            self.leave_room(client_socket)
            if client_socket in self.clients:
                del self.clients[client_socket]
            client_socket.close()
        except Exception as e:
            print(f"❌ Erreur disconnect: {e}")
    
    def shutdown(self):
        print("\n🛑 Arrêt du serveur...")
        self.running = False
        if self.server_socket:
            try:
                self.server_socket.close()
            except:
                pass
        print("✅ Serveur arrêté")

if __name__ == "__main__":
    server = ChessServer(host='0.0.0.0', port=5555)
    
    try:
        server.start()
    except KeyboardInterrupt:
        print("\n⌨️  Interruption clavier détectée")
        server.shutdown()
    except Exception as e:
        print(f"\n❌ Erreur fatale: {e}")
        server.shutdown()