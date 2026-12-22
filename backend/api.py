import mediapipe
from flask import Flask, request, jsonify, g, make_response
from flask_cors import CORS
from datetime import datetime
import time
import re
from threading import Lock

from dotenv import load_dotenv
from functools import wraps
import os
import json
import base64
import cv2
import numpy as np

# import existing classes from app
from app.analyzers import EmotionAnalyzer, FaceAnalyzer, GestureAnalyzer
from app.managers import SessionManager, ReportManager
from app.auth import signup, login, verify_token

# load environment variables
load_dotenv()

# initialize Flask app
app = Flask(__name__)
app.url_map.strict_slashes = False
CORS(app)  # enable CORS for all routes

# initialize managers; each active session owns its analysis state
emotion_inference_lock = Lock()
session_manager = SessionManager()
report_manager = ReportManager()

# store active sessions
active_sessions = {}

def active_session_info(session_file, user_id, start_time, frames_saved=0):
    return {
        'session_file': session_file,
        'user_id': user_id,
        'start_time': start_time,
        'last_emotion_time': 0,
        'emotion': None,
        'emotion_scores': {},
        'frames_saved': frames_saved,
        'lock': Lock(),
    }


def load_existing_sessions():
    """Restore unfinished sessions whose owner is known."""
    loaded_count = 0
    for filename in session_manager.list_sessions():
        if not filename.startswith('session_'):
            continue
        session_file = os.path.join(session_manager.data_dir, filename)
        try:
            with open(session_file, 'r', encoding='utf-8') as file:
                data = json.load(file)
            user_id = data.get('user_id')
            if type(user_id) is not int or data.get('end_time') is not None:
                continue
            start_time = data['start_time']
            if isinstance(start_time, str):
                start_time = datetime.strptime(start_time, '%Y-%m-%d %H:%M:%S').timestamp()
            session_id = filename[len('session_'):-len('.json')]
            active_sessions[session_id] = active_session_info(
                session_file, user_id, float(start_time), len(data.get('frames', []))
            )
            loaded_count += 1
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            print(f"Error loading session {filename}: {error}")
    print(f"Loaded {loaded_count} active sessions from disk")


load_existing_sessions()


def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user_id = verify_token()
        if not user_id:
            return jsonify({'success': False, 'error': 'Authentication required'}), 401
        g.user_id = user_id
        response = make_response(f(*args, **kwargs))
        response.headers['Cache-Control'] = 'no-store'
        return response
    return decorated


def require_active_session(f):
    @wraps(f)
    def decorated(session_id):
        session_info = active_sessions.get(session_id)
        if session_info is None or session_info.get('user_id') != g.user_id:
            return jsonify({'success': False, 'error': 'Session not found'}), 404
        with session_info['lock']:
            if active_sessions.get(session_id) is not session_info:
                return jsonify({'success': False, 'error': 'Session not found'}), 404
            g.session_info = session_info
            return f(session_id)
    return decorated


def read_owned_session(session_id):
    """Read a persisted session only when it belongs to the authenticated user."""
    if not re.fullmatch(r'[A-Za-z0-9_-]+', session_id):
        return None
    filename = f'session_{session_id}.json'
    try:
        with open(os.path.join(session_manager.data_dir, filename), 'r', encoding='utf-8') as file:
            data = json.load(file)
        if type(data.get('user_id')) is int and data['user_id'] == g.user_id:
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return None


@app.route('/api/sessions/start', methods=['POST'])
@require_auth
def start_session():
    """Start a new analysis session"""
    try:
        session_file, start_time = session_manager.create_session(g.user_id)
        session_id = os.path.basename(session_file).replace('session_', '').replace('.json', '')
        
        active_sessions[session_id] = active_session_info(session_file, g.user_id, start_time)

        return jsonify({
            'success': True,
            'session_id': session_id,
            'start_time': datetime.fromtimestamp(start_time).strftime('%Y-%m-%d %H:%M:%S')
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sessions/<session_id>/analyze', methods=['POST'])
@require_auth
@require_active_session
def analyze_frame(session_id):
    """Analyze a frame from the frontend"""
    try:
        # get session info
        session_info = g.session_info
        
        # get frame data from request
        if 'frame' not in request.json:
            return jsonify({'success': False, 'error': 'No frame data provided'}), 400
        
        # decode base64 image
        encoded_frame = request.json['frame'].split(',')[1] if ',' in request.json['frame'] else request.json['frame']
        nparr = np.frombuffer(base64.b64decode(encoded_frame), np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if frame is None:
            return jsonify({'success': False, 'error': 'Invalid image data'}), 400

        if 'emotion_analyzer' not in session_info:
            session_info.update({
                'emotion_analyzer': EmotionAnalyzer(),
                'face_analyzer': FaceAnalyzer(),
                'gesture_analyzer': GestureAnalyzer(),
            })
        
        # get current time
        current_time = time.time()
        
        # process emotions at intervals
        emotion = session_info['emotion']
        emotion_scores = session_info['emotion_scores']
        
        if current_time - session_info['last_emotion_time'] >= 1.0:  # 1 second intervals
            with emotion_inference_lock:
                emotion, emotion_scores = session_info['emotion_analyzer'].analyze(frame)
            session_info['emotion'] = emotion
            session_info['emotion_scores'] = emotion_scores
            session_info['last_emotion_time'] = current_time
        
        # process face
        face_frame, face_detected = session_info['face_analyzer'].analyze(frame)
        
        # process gesture
        _, gestures = session_info['gesture_analyzer'].analyze(face_frame)
        
        # create response data
        response_data = {
            'success': True,
            'emotion': {
                'dominant': emotion if emotion and emotion != "Unknown" else None,
                'scores': emotion_scores if emotion and emotion != "Unknown" else {}
            },
            'face_detected': face_detected,
            'gestures': [
                {
                    'type': gesture['type'],
                    'landmarks': gesture['landmarks']
                } for gesture in (gestures if gestures else [])
            ],
            'timestamp': current_time - session_info['start_time'],
            'time_str': f"{int((current_time - session_info['start_time']) // 60):02d}:{int((current_time - session_info['start_time']) % 60):02d}"
        }
        
        return jsonify(response_data)
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sessions/<session_id>/save-frame', methods=['POST'])
@require_auth
@require_active_session
def save_frame(session_id):
    """Save the current frame data to the session"""
    try:
        # get session info
        session_info = g.session_info
        
        # get data from request
        data = request.json
        
        # get current time
        current_time = time.time()
        elapsed_time = current_time - session_info['start_time']
        
        # save frame data
        frames_saved = session_manager.save_frame_data(
            session_info['session_file'],
            elapsed_time,
            data.get('emotion', {}).get('dominant'),
            data.get('emotion', {}).get('scores', {}),
            data.get('gestures', [])
        )
        
        session_info['frames_saved'] = frames_saved
        
        return jsonify({
            'success': True,
            'frames_saved': frames_saved
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sessions/<session_id>/end', methods=['POST'])
@require_auth
@require_active_session
def end_session(session_id):
    """End an analysis session and generate a report"""
    try:
        # get session info
        session_info = g.session_info
        
        # finalize session
        report_file = session_manager.finalize_session(
            session_info['session_file'],
            session_info['start_time']
        )
        
        # remove session from active sessions
        del active_sessions[session_id]
        if 'face_analyzer' in session_info:
            try:
                session_info['face_analyzer'].face_mesh.close()
                session_info['gesture_analyzer'].hands.close()
            except Exception as error:
                app.logger.warning('Could not close session analyzers: %s', error)
        
        return jsonify({
            'success': True,
            'report': os.path.basename(report_file) if report_file else None
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sessions', methods=['GET'])
@require_auth
def list_sessions():
    """List all available sessions"""
    try:
        sessions = session_manager.list_sessions()
        
        # get session details
        session_details = []
        for session_file in sessions:
            try:
                if not session_file.startswith('session_'):
                    continue
                session_id = session_file[len('session_'):-len('.json')]
                session_data = read_owned_session(session_id)
                if session_data is None:
                    continue
                session_details.append({
                    'id': session_id,
                    'filename': session_file,
                    'start_time': session_data.get('start_time'),
                    'end_time': session_data.get('end_time'),
                    'duration': session_data.get('duration'),
                    'frames_count': len(session_data.get('frames', []))
                })
            except Exception as e:
                print(f"Error reading session file {session_file}: {e}")
        
        return jsonify({
            'success': True,
            'sessions': session_details
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/sessions/<session_id>', methods=['GET'])
@require_auth
def get_session_data(session_id):
    """Get detailed data for a specific session"""
    try:
        session_file = f"session_{session_id}.json"
        session_data = read_owned_session(session_id)
        if session_data is None:
            return jsonify({'success': False, 'error': 'Session not found'}), 404

        return jsonify({
            'success': True,
            'session': {
                'id': session_id,
                'filename': session_file,
                'data': session_data
            }
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/reports', methods=['GET'])
@require_auth
def list_reports():
    """List all available reports"""
    try:
        # Look for files ending with '.md'
        reports = [f for f in os.listdir(report_manager.reports_dir) if f.endswith('.md')]

        # get report details
        report_details = []
        for report_file in reports:
            try:
                if not report_file.startswith('report_'):
                    continue
                report_id = report_file[len('report_'):-len('.md')]
                session_data = read_owned_session(report_id)
                if session_data is None:
                    continue
                session_info = {
                    'start_time': session_data.get('start_time'),
                    'end_time': session_data.get('end_time'),
                    'duration': session_data.get('duration')
                }

                report_details.append({
                    'id': report_id,
                    'filename': report_file,
                    'session_info': session_info
                })
            except Exception as e:
                # Log the error but continue processing other files
                print(f"Error processing report file {report_file}: {e}")

        return jsonify({
            'success': True,
            'reports': report_details
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/reports/<report_id>', methods=['GET'])
@require_auth
def get_report_data(report_id):
    """Get content of a specific report"""
    try:
        if read_owned_session(report_id) is None:
            return jsonify({'success': False, 'error': 'Report not found'}), 404

        report_file = f"report_{report_id}.md"
        filepath = os.path.join(report_manager.reports_dir, report_file)
        
        if not os.path.exists(filepath):
            return jsonify({'success': False, 'error': 'Report not found'}), 404

        # Read the content of the .md file as plain text
        with open(filepath, 'r', encoding='utf-8') as f:
            report_content = f.read()

        return jsonify({
            'success': True,
            'report': {
                'id': report_id,
                'filename': report_file,
                'content': report_content # Return the text content
            }
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/auth/signup', methods=['POST'])
def handle_signup():
    return signup()

@app.route('/api/auth/login', methods=['POST'])
def handle_login():
    return login()

@app.route('/api/protected', methods=['GET'])
@require_auth
def protected():
    return jsonify({'message': 'This is a protected route'}), 200

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)