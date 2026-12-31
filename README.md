# 🏏 Cricket Analytics & Performance Prediction System

A web-based cricket management and analytics application developed using **Python Flask and PostgreSQL**. The system helps manage players, matches, tournaments, team performance, and cricket statistics through an interactive dashboard.

## 🚀 Project Overview

The Cricket Analytics & Performance Prediction System is designed to organize cricket data and provide useful insights into player and team performance.

It includes an admin dashboard, player management, match scorecards, tournament management, batting and bowling statistics, reports, and a baseline performance estimation feature.

## ✨ Key Features

### 🔐 Admin Authentication
- Admin Login and Logout
- Protected admin dashboard
- Secure session handling
- CSRF protection

### 📊 Dashboard & Analytics
- Total matches and runs
- Total wickets
- Top batting performers
- Top bowling performers
- Team performance and form
- Interactive charts and statistics

### 👤 Player Management
- Add new players
- Edit player information
- Delete players
- Search and manage player records

### 🏏 Match Management
- Create and manage matches
- Match scorecards
- Batting and bowling records
- Automatic winner and match-margin calculation
- Match formats: T10, T20 and ODI
- Edit and delete matches

### 🏆 Tournament Management
- Create tournaments
- Manage tournament teams
- Add up to 15 players per team
- Manage Playing XI (up to 11 players per team)
- Tournament points table
- Win and tie points calculation

### 📈 Reports & Performance Estimation
- Batting statistics
- Bowling statistics
- Team win/loss reports
- Player performance estimates

## 🛠️ Technologies Used

| Technology | Purpose |
|---|---|
| Python | Backend programming |
| Flask | Web framework |
| PostgreSQL | Database |
| HTML5 | Web structure |
| CSS3 | Styling |
| JavaScript | Frontend interaction |
| SQL | Database queries |

## 💻 Installation & Setup

### 1. Clone the Repository

```bash
git clone https://github.com/abdullahmunawar856/Cricket-Analytics-Performance-Prediction-System.git
```

### 2. Open Project Folder

```bash
cd Cricket-Analytics-Performance-Prediction-System
```

### 3. Create Virtual Environment

```bash
python -m venv venv
```

Activate it on Windows:

```bash
venv\Scripts\activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Create PostgreSQL Database

Create a database named:

```sql
CREATE DATABASE cricket_analytics;
```

Run the `schema.sql` file in pgAdmin Query Tool.

For an existing database, apply the required migration files:

- `migration.sql`
- `migration_playing_xi.sql`

### 6. Configure Environment Variables

Create a `.env` file in the project folder and configure the database connection, Flask secret key, and admin credentials according to the variables used in `app.py`.

**Important:** Never upload your `.env` file or database password to GitHub.

### 7. Run the Application

```bash
python app.py
```

Open your browser and visit:

```text
http://127.0.0.1:5000
```

## 🗄️ Database

The project uses PostgreSQL to store and manage:

- Player records
- Match information
- Batting statistics
- Bowling statistics
- Tournament information
- Team and Playing XI records

## 📌 Important Note

The performance estimation feature currently uses a baseline calculation based on available historical averages. It is not a trained machine learning model.

The included sample figures are illustrative academic demo data, not verified live cricket statistics.

## 👨‍💻 Developer

**Malik Muhammad Abdullah Bhutta**

Data Science Student  
The Islamia University of Bahawalpur

## 🎓 Project Type

Academic Database System Project

---

⭐ If you find this project interesting, feel free to explore the repository and its features.

**GitHub Repository:**  
https://github.com/abdullahmunawar856/Cricket-Analytics-Performance-Prediction-System


## 📸 Project Screenshots

### 1. Admin Login
![Admin Login](screenshots/admin_login.png.png)

### 2. Dashboard
![Dashboard](screenshots/dashboard.png.png)

### 3. Matches
![Matches](screenshots/matches.png.png)

### 4. Results
![Results](screenshots/results.png.png)

### 5. Tournaments
![Tournaments](screenshots/tournament.png.png)


