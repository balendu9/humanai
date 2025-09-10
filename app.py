from flask import Flask, request, jsonify
 
from config import Config
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text 
import requests 
import json 
import re 
import os 
import google.generativeai as genai 
from dotenv import load_dotenv 
from flask_cors import CORS

load_dotenv()

genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
scoreai = genai.GenerativeModel("gemini-2.5-flash")

app = Flask(__name__)
app.config.from_object(Config)
# db.init_app(app)
CORS(app) 
db = SQLAlchemy(app) 

class Week(db.Model):
    weekid = db.Column(db.Integer, primary_key=True, autoincrement=True)
    gameprompt = db.Column(db.Text, nullable=False)

    def to_dict(self):
        return {
            'weekid': self.weekid,
            'gameprompt': self.gameprompt
        }


with app.app_context():
    db.create_all() 


def require_api_key(f):
    from functools import wraps 
    @wraps(f)
    def decorated_function(*args, **kwargs):
        api_key = request.headers.get('x-api-key')
        if api_key != app.config['API_KEY']:
            return jsonify({'error': 'Unauthorized'}), 401
        return f(*args, **kwargs)
    return decorated_function 

@app.route('/weeks', methods=['GET'])
@require_api_key
def get_weeks():
    weeks = Week.query.all()
    return jsonify([week.to_dict() for week in weeks])

@app.route('/week', methods=['POST'])
@require_api_key 
def create_week():
    data = request.json 
    prompt = data.get('gameprompt')
    if not prompt:
        return jsonify({'error': 'gameprompt is required'}), 400

    new_week = Week(gameprompt=prompt) 
    db.session.add(new_week)
    db.session.commit() 

    weekid = new_week.weekid    
    table_name = f"tableweek{weekid}"

    create_table_sql = f"""
        CREATE TABLE {table_name} (
            userid TEXT NOT NULL,
            answer TEXT,
            score INTEGER DEFAULT 0,
            PRIMARY KEY (userid)
        );
    """

    db.session.execute(text(create_table_sql))
    db.session.commit()
    print("new week added, {weekid}")
    return jsonify({'message': 'Week created', 'weekid': weekid}), 201
    

@app.route('/submit-answer', methods=['POST'])
# @require_api_key
def submit_answer():
    data = request.json 
    weekid = data.get('weekid')
    userid = data.get('userid')
    answer = data.get('answer')

    if not all([weekid, userid, answer]):
        return jsonify({'error': 'weekid, userid, and answer are required'}), 400

    week = Week.query.get(weekid)
    if not week:
        return jsonify({'error': 'Invalid weekid'}), 404
    
    question = week.gameprompt 
    
    final_prompt = f"""
    You are an AI evaluator. A question is provided, and the user’s answer is given. You must score how convinced you are by the answer on a scale from 0 to 100, where 0 means you are not convinced at all, and 100 means you are fully convinced.
    Be brutal in your assessment and do not hesitate to give a low score if the answer is weak.
    Output only the numerical score, with up to three decimal places if necessary. Do not include any text, explanation, or formatting—just the number.

    Question: {question}
    User's Answer: {answer}
    """
    response = scoreai.generate_content(final_prompt)
    print(response)
    score_text = response.candidates[0].content.parts[0].text
    score = float(score_text.strip())
    table_name = f"tableweek{weekid}"
    insert_sql = f"""
    INSERT OR REPLACE INTO {table_name} (userid, answer, score)
    VALUES (:userid, :answer, :score)
    """

    db.session.execute(text(insert_sql),  {'userid': userid, 'answer': answer, 'score': score})
    db.session.commit()
    print("added data to table")
    
    return jsonify({
        'weekid': weekid,
        'userid': userid, 
        'answer': answer,
        'score': score
    }), 200
 
@app.route('/leaderboard/<int:weekid>', methods=["GET"])
def leaderboard(weekid):
    table_name = f"tableweek{weekid}"

    check_table_sql = f"""
    SELECT name FROM sqlite_master WHERE type='table' AND name=:table_name
    """
    result = db.session.execute(text(check_table_sql), {'table_name': table_name}).fetchone()
    if not result:
        return jsonify({'error': 'Invalid weekid or table does not exist'}), 404

    query_sql = f"""
    SELECT userid, score FROM {table_name}
    ORDER BY score DESC
    """
    results = db.session.execute(text(query_sql)).fetchall()

    leaderboard = [{'userid': row['userid'], 'score': row['score']} for row in results]

    return jsonify({'weekid': weekid, 'leaderboard': leaderboard}), 200




if __name__ == '__main__':
    app.run(debug=True)




