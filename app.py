from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash
import pyodbc

app = Flask(__name__)
app.secret_key = "karate_club_secret_key"

# عدّل SERVER_NAME لو اسم السيرفر عندك في SSMS مختلف (مثلاً r".\SQLEXPRESS")
SERVER_NAME = r"localhost"
DATABASE_NAME = "P3 - KarateClub"


def get_connection():
    conn_str = (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        f"SERVER={SERVER_NAME};"
        f"DATABASE={DATABASE_NAME};"
        "Trusted_Connection=yes;"
    )
    return pyodbc.connect(conn_str)


# ==========================================
# 1. Dashboard (الصفحة الرئيسية والإحصائيات)
# ==========================================
@app.route("/")
def dashboard():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT
            (SELECT COUNT(*) FROM [dbo].[Members] WHERE IsActive = 1) AS ActiveMembers,
            (SELECT COUNT(*) FROM [dbo].[Instructors]) AS TotalInstructors,
            (SELECT ISNULL(SUM(Amount), 0) FROM [dbo].[Payments]) AS TotalRevenue,
            (SELECT COUNT(*) FROM [dbo].[BeltTests] WHERE Result = 1) AS PassedTests,
            (SELECT COUNT(*) FROM [dbo].[BeltTests]) AS TotalTests
    """)
    stats = cur.fetchone()

    cur.execute("""
        SELECT b.RankName, COUNT(m.MemberID) AS MembersCount
        FROM [dbo].[BeltRanks] b
        LEFT JOIN [dbo].[Members] m ON b.RankID = m.LastBeltRank
        GROUP BY b.RankID, b.RankName
        ORDER BY b.RankID
    """)
    belt_dist = cur.fetchall()

    cur.execute("""
        SELECT TOP 8 pay.PaymentID, p.Name AS MemberName, pay.Amount, pay.[Date]
        FROM [dbo].[Payments] pay
        JOIN [dbo].[Members] m ON pay.MemberID = m.MemberID
        JOIN [dbo].[Persons] p ON m.PersonID = p.PersonID
        ORDER BY pay.PaymentID DESC
    """)
    recent_payments = cur.fetchall()

    conn.close()
    return render_template(
        "dashboard.html",
        stats=stats,
        belt_dist=belt_dist,
        recent_payments=recent_payments,
    )


# ==========================================
# 2. Persons (عرض + إضافة + تعديل + حذف آمن / متسلسل)
# ==========================================
@app.route("/persons")
def persons():
    q = request.args.get("q", "").strip()
    conn = get_connection()
    cur = conn.cursor()

    if q:
        cur.execute("""
            SELECT TOP 50 p.PersonID, p.Name, p.Address, p.ContactInfo,
                   CASE WHEN m.MemberID IS NOT NULL THEN 1 ELSE 0 END AS IsMember,
                   CASE WHEN i.InstructorID IS NOT NULL THEN 1 ELSE 0 END AS IsInstructor
            FROM [dbo].[Persons] p
            LEFT JOIN [dbo].[Members] m ON p.PersonID = m.PersonID
            LEFT JOIN [dbo].[Instructors] i ON p.PersonID = i.PersonID
            WHERE p.Name LIKE ? OR p.ContactInfo LIKE ?
            ORDER BY p.PersonID DESC
        """, (f"%{q}%", f"%{q}%"))
    else:
        cur.execute("""
            SELECT TOP 50 p.PersonID, p.Name, p.Address, p.ContactInfo,
                   CASE WHEN m.MemberID IS NOT NULL THEN 1 ELSE 0 END AS IsMember,
                   CASE WHEN i.InstructorID IS NOT NULL THEN 1 ELSE 0 END AS IsInstructor
            FROM [dbo].[Persons] p
            LEFT JOIN [dbo].[Members] m ON p.PersonID = m.PersonID
            LEFT JOIN [dbo].[Instructors] i ON p.PersonID = i.PersonID
            ORDER BY p.PersonID DESC
        """)

    rows = cur.fetchall()
    conn.close()
    return render_template("persons.html", persons=rows, q=q)


@app.route("/persons/add", methods=["POST"])
def add_person():
    name = request.form["name"].strip()
    address = request.form.get("address", "").strip() or None
    contact = request.form["contact"].strip()

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT ISNULL(MAX(PersonID), 0) + 1 FROM [dbo].[Persons]")
        new_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO [dbo].[Persons] (PersonID, Name, Address, ContactInfo) VALUES (?, ?, ?, ?)",
            (new_id, name, address, contact),
        )
        conn.commit()
        flash(f"Person '{name}' added successfully (ID: {new_id}).", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Error adding person: {e}", "danger")
    finally:
        conn.close()
    return redirect(url_for("persons"))


@app.route("/persons/edit/<int:person_id>", methods=["POST"])
def edit_person(person_id):
    name = request.form["name"].strip()
    address = request.form.get("address", "").strip() or None
    contact = request.form["contact"].strip()

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE [dbo].[Persons] SET Name = ?, Address = ?, ContactInfo = ? WHERE PersonID = ?",
            (name, address, contact, person_id),
        )
        conn.commit()
        flash(f"Person #{person_id} updated successfully across all linked records.", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Error updating person: {e}", "danger")
    finally:
        conn.close()
    return redirect(url_for("persons"))


@app.route("/persons/delete/<int:person_id>", methods=["POST"])
def delete_person(person_id):
    mode = request.form.get("mode", "safe")  # 'safe' or 'cascade'
    conn = get_connection()
    cur = conn.cursor()

    try:
        if mode == "safe":
            # حذف مباشر: هيفشل تلقائيًا لو مربوط بـ Member أو Instructor بسبب الـ FK
            cur.execute("DELETE FROM [dbo].[Persons] WHERE PersonID = ?", (person_id,))
            conn.commit()
            flash(f"Person #{person_id} deleted successfully.", "success")
        else:
            # حذف متسلسل منظم داخل Transaction بالترتيب العكسي للعلاقات
            cur.execute("SELECT MemberID FROM [dbo].[Members] WHERE PersonID = ?", (person_id,))
            member_ids = [r[0] for r in cur.fetchall()]

            cur.execute("SELECT InstructorID FROM [dbo].[Instructors] WHERE PersonID = ?", (person_id,))
            instructor_ids = [r[0] for r in cur.fetchall()]

            for mid in member_ids:
                cur.execute("DELETE FROM [dbo].[BeltTests] WHERE MemberID = ?", (mid,))
                cur.execute("DELETE FROM [dbo].[SubscriptionPeriods] WHERE MemberID = ?", (mid,))
                cur.execute("DELETE FROM [dbo].[Payments] WHERE MemberID = ?", (mid,))
                cur.execute("DELETE FROM [dbo].[MemberInstructors] WHERE MemberID = ?", (mid,))
                cur.execute("DELETE FROM [dbo].[Members] WHERE MemberID = ?", (mid,))

            for iid in instructor_ids:
                cur.execute("DELETE FROM [dbo].[BeltTests] WHERE TestedByInstructorID = ?", (iid,))
                cur.execute("DELETE FROM [dbo].[MemberInstructors] WHERE InstructorID = ?", (iid,))
                cur.execute("DELETE FROM [dbo].[Instructors] WHERE InstructorID = ?", (iid,))

            cur.execute("DELETE FROM [dbo].[Persons] WHERE PersonID = ?", (person_id,))
            conn.commit()
            flash(f"Person #{person_id} and all related records deleted cleanly (Cascade).", "warning")

    except pyodbc.IntegrityError:
        conn.rollback()
        flash(
            f"Cannot delete Person #{person_id} (Foreign Key Constraint): "
            "linked to a Member or Instructor record. Use Cascade Delete if you want to remove all related data.",
            "danger",
        )
    except Exception as e:
        conn.rollback()
        flash(f"Delete failed: {e}", "danger")
    finally:
        conn.close()

    return redirect(url_for("persons"))


# ==========================================
# 3. Members (عرض + إضافة عضو + سجل المدفوعات والاختبارات بالـ Functions)
# ==========================================
@app.route("/members")
def members():
    q = request.args.get("q", "").strip()
    selected_id = request.args.get("details", type=int)

    conn = get_connection()
    cur = conn.cursor()

    if q:
        cur.execute("""
            SELECT TOP 50 m.MemberID, p.Name, p.ContactInfo, m.EmergencyContactInfo,
                   b.RankName, m.IsActive, [dbo].[fn_GetMemberTotalPayments](m.MemberID) AS TotalPaid
            FROM [dbo].[Members] m
            JOIN [dbo].[Persons] p ON m.PersonID = p.PersonID
            JOIN [dbo].[BeltRanks] b ON m.LastBeltRank = b.RankID
            WHERE p.Name LIKE ? OR CAST(m.MemberID AS NVARCHAR) = ?
            ORDER BY m.MemberID DESC
        """, (f"%{q}%", q))
    else:
        cur.execute("""
            SELECT TOP 50 m.MemberID, p.Name, p.ContactInfo, m.EmergencyContactInfo,
                   b.RankName, m.IsActive, [dbo].[fn_GetMemberTotalPayments](m.MemberID) AS TotalPaid
            FROM [dbo].[Members] m
            JOIN [dbo].[Persons] p ON m.PersonID = p.PersonID
            JOIN [dbo].[BeltRanks] b ON m.LastBeltRank = b.RankID
            ORDER BY m.MemberID DESC
        """)
    member_rows = cur.fetchall()

    cur.execute("SELECT RankID, RankName FROM [dbo].[BeltRanks] ORDER BY RankID")
    ranks = cur.fetchall()

    member_tests = []
    if selected_id:
        cur.execute("SELECT * FROM [dbo].[fn_GetMemberBeltTests](?)", (selected_id,))
        member_tests = cur.fetchall()

    conn.close()
    return render_template(
        "members.html",
        members=member_rows,
        ranks=ranks,
        q=q,
        selected_id=selected_id,
        member_tests=member_tests,
    )


@app.route("/members/add", methods=["POST"])
def add_member():
    name = request.form["name"].strip()
    address = request.form.get("address", "").strip() or None
    contact = request.form["contact"].strip()
    emergency = request.form["emergency"].strip()
    rank_id = int(request.form.get("rank_id", 1))
    is_active = 1 if request.form.get("is_active") == "1" else 0

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT ISNULL(MAX(PersonID), 0) + 1 FROM [dbo].[Persons]")
        new_person_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO [dbo].[Persons] (PersonID, Name, Address, ContactInfo) VALUES (?, ?, ?, ?)",
            (new_person_id, name, address, contact),
        )

        cur.execute("SELECT ISNULL(MAX(MemberID), 0) + 1 FROM [dbo].[Members]")
        new_member_id = cur.fetchone()[0]
        cur.execute(
            """INSERT INTO [dbo].[Members]
               (MemberID, PersonID, EmergencyContactInfo, LastBeltRank, IsActive)
               VALUES (?, ?, ?, ?, ?)""",
            (new_member_id, new_person_id, emergency, rank_id, is_active),
        )
        conn.commit()
        flash(f"New Member '{name}' created (MemberID: {new_member_id}).", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Error adding member: {e}", "danger")
    finally:
        conn.close()
    return redirect(url_for("members"))


# ==========================================
# 4. Renew Subscription (استدعاء Stored Procedure)
# ==========================================
@app.route("/renew", methods=["GET", "POST"])
def renew():
    conn = get_connection()
    cur = conn.cursor()

    if request.method == "POST":
        member_id = int(request.form["member_id"])
        amount = float(request.form["amount"])
        months = int(request.form["months"])
        try:
            cur.execute(
                "EXEC [dbo].[sp_RenewMemberSubscription] @MemberID=?, @Amount=?, @Months=?",
                (member_id, amount, months),
            )
            result = cur.fetchone()
            conn.commit()
            flash(
                f"Subscription renewed! PaymentID #{result.CreatedPaymentID} & PeriodID #{result.CreatedPeriodID} created.",
                "success",
            )
        except Exception as e:
            conn.rollback()
            flash(f"Renewal error: {e}", "danger")

    cur.execute("""
        SELECT TOP 20 sp.PeriodID, m.MemberID, p.Name AS MemberName,
               sp.StartDate, sp.EndDate, sp.Fees, sp.PaymentID
        FROM [dbo].[SubscriptionPeriods] sp
        JOIN [dbo].[Members] m ON sp.MemberID = m.MemberID
        JOIN [dbo].[Persons] p ON m.PersonID = p.PersonID
        ORDER BY sp.PeriodID DESC
    """)
    periods = cur.fetchall()

    cur.execute("""
        SELECT TOP 100 m.MemberID, p.Name
        FROM [dbo].[Members] m
        JOIN [dbo].[Persons] p ON m.PersonID = p.PersonID
        ORDER BY m.MemberID DESC
    """)
    members_list = cur.fetchall()

    conn.close()
    return render_template("renew.html", periods=periods, members_list=members_list)


# ==========================================
# 5. Belt Tests (تسجيل اختبار وتشغيل الـ Trigger تلقائيًا)
# ==========================================
@app.route("/tests", methods=["GET", "POST"])
def tests():
    conn = get_connection()
    cur = conn.cursor()

    if request.method == "POST":
        member_id = int(request.form["member_id"])
        rank_id = int(request.form["rank_id"])
        instructor_id = int(request.form["instructor_id"])
        result = int(request.form["result"])  # 1 = Passed, 0 = Failed
        try:
            cur.execute("SELECT ISNULL(MAX(TestID), 0) + 1 FROM [dbo].[BeltTests]")
            new_test_id = cur.fetchone()[0]

            cur.execute(
                """INSERT INTO [dbo].[BeltTests]
                   (TestID, MemberID, RankID, Result, [Date], TestedByInstructorID, PaymentID)
                   VALUES (?, ?, ?, ?, ?, ?, NULL)""",
                (new_test_id, member_id, rank_id, result, datetime.now(), instructor_id),
            )
            conn.commit()
            if result == 1:
                flash(
                    f"Test #{new_test_id} recorded as PASSED! Trigger automatically updated the member's belt rank if higher.",
                    "success",
                )
            else:
                flash(f"Test #{new_test_id} recorded as FAILED.", "warning")
        except Exception as e:
            conn.rollback()
            flash(f"Error recording test: {e}", "danger")

    cur.execute("""
        SELECT TOP 20 bt.TestID, m.MemberID, mp.Name AS MemberName,
               b.RankName, bt.Result, bt.[Date], ip.Name AS InstructorName
        FROM [dbo].[BeltTests] bt
        JOIN [dbo].[Members] m ON bt.MemberID = m.MemberID
        JOIN [dbo].[Persons] mp ON m.PersonID = mp.PersonID
        JOIN [dbo].[BeltRanks] b ON bt.RankID = b.RankID
        JOIN [dbo].[Instructors] i ON bt.TestedByInstructorID = i.InstructorID
        JOIN [dbo].[Persons] ip ON i.PersonID = ip.PersonID
        ORDER BY bt.TestID DESC
    """)
    recent_tests = cur.fetchall()

    cur.execute("""
        SELECT TOP 100 m.MemberID, p.Name
        FROM [dbo].[Members] m
        JOIN [dbo].[Persons] p ON m.PersonID = p.PersonID
        ORDER BY m.MemberID DESC
    """)
    members_list = cur.fetchall()

    cur.execute("""
        SELECT i.InstructorID, p.Name
        FROM [dbo].[Instructors] i
        JOIN [dbo].[Persons] p ON i.PersonID = p.PersonID
        ORDER BY i.InstructorID
    """)
    instructors_list = cur.fetchall()

    cur.execute("SELECT RankID, RankName FROM [dbo].[BeltRanks] ORDER BY RankID")
    ranks = cur.fetchall()

    conn.close()
    return render_template(
        "tests.html",
        recent_tests=recent_tests,
        members_list=members_list,
        instructors_list=instructors_list,
        ranks=ranks,
    )


if __name__ == "__main__":
    app.run(debug=True)