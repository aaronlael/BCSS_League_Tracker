
import datetime as dt
from decimal import Decimal, InvalidOperation
import mysql.connector
import os
import pytz
from tag_history import select_current_tag_holders

MOUNTAIN_TZ = pytz.timezone('America/Denver')
STICKER_MATERIAL_COST = Decimal("92.00")


def connect_to_mysql() -> tuple:
    try:
        mydb = mysql.connector.connect(
            host=os.getenv("host"),
            user=os.getenv("user"),
            password=os.getenv("password"),
            database=os.getenv("database")
        )
        return mydb, None
    except mysql.connector.Error as err:
        print(f"Error connecting to MySQL: {err}")
        return None, str(err)


def add_player(player_data) -> bool:
    """Adds a player to the BCSS_Players table.

    Args:
        player_data: A dictionary containing player data.
    """
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        sql = """
            INSERT INTO BCSS_Players (date, name, tag_in, tag_out, payout_in, CTP1, CTP2, ace_pot, place, payout_dollars)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        val = (
            player_data.get("date"),
            player_data.get("name"),
            player_data.get("tag_in"),
            player_data.get("tag_out"),
            player_data.get("payout_in"),
            player_data.get("CTP1"),
            player_data.get("CTP2"),
            player_data.get("ace_pot"),
            player_data.get("place"),
            player_data.get("payout_dollars")
        )
        mycursor.execute(sql, val)
        player_rowcount = mycursor.rowcount
        if player_data.get("ace_pot"):
            mycursor.execute("""
                INSERT INTO BCSS_Ace_Pot_Transactions
                    (transaction_date, transaction_type, amount, player_name)
                VALUES (%s, 'contribution', %s, %s)
            """, (
                player_data.get("date"),
                Decimal("1.00"),
                player_data.get("name"),
            ))
        mydb.commit()
        print(player_rowcount, "record inserted.")
        return True, None #return success and no error
    except mysql.connector.Error as err:
        print(f"Error inserting player: {err}")
        mydb.rollback() #rollback on error
        return False, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()

def get_players(date_str) -> tuple:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = "SELECT id, name FROM BCSS_Players WHERE date = %s"

        # Convert the date string to a datetime.date object for proper comparison
        try:
            date_object = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return None, "Invalid date format. Please use YYYY-MM-DD."

        mycursor.execute(sql, (date_object,))  # Use a tuple for parameter binding
        results = mycursor.fetchall()
        return results, None
    except mysql.connector.Error as err:
        print(f"Error retrieving players: {err}")
        return None, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()


def get_player_for_tag_on_date(date_str, tag_number) -> tuple:
    try:
        date_object = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return None, "Invalid date format. Please use YYYY-MM-DD."

    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        sql = """
            SELECT name
            FROM BCSS_Players
            WHERE date = %s AND tag_in = %s
            LIMIT 1
        """
        mycursor.execute(sql, (date_object, tag_number))
        result = mycursor.fetchone()
        return (result[0] if result else None), None
    except mysql.connector.Error as err:
        print(f"Error retrieving player for tag: {err}")
        return None, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()



def update_player_place(player_updates):
    """Updates the 'place' for multiple players in the database.

    Args:
        player_updates: A list of dictionaries, where each dictionary has 'id' and 'place' keys.
    """

    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message

    try:
        mycursor = mydb.cursor()
        for player in player_updates:
            player_id = player.get("id")
            player_place = player.get("place")
            player_name = player.get("name")
            player_score = player.get("score")

            if player_id is None or player_place is None:
                print("Error: Player data missing 'id' or 'place'.")
                return False, "Player data missing 'id' or 'place'."

            sql = "UPDATE BCSS_Players SET place = %s, name = %s, score = %s WHERE id = %s"
            val = (player_place, player_name, player_score, player_id)
            mycursor.execute(sql, val)

        mydb.commit()  # Commit changes after all updates
        print(mycursor.rowcount, "record(s) updated.")
        return True, None
    except mysql.connector.Error as err:
        print(f"Error updating player place: {err}")
        mydb.rollback()
        return False, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()


def update_tag_out(date_str):
    mydb, error_message = connect_to_mysql()
    if error_message:
        return False, error_message

    try:
        mycursor = mydb.cursor()

        # 1. Retrieve available tag_in values for the given date
        sql_select_tags = """
            SELECT DISTINCT tag_in
            FROM BCSS_Players
            WHERE date = %s AND tag_in IS NOT NULL
            ORDER BY tag_in ASC
        """
        try:
            date_object = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return False, "Invalid date format. Please use ентитету-MM-DD."
        mycursor.execute(sql_select_tags, (date_object,))
        available_tags = [tag[0] for tag in mycursor.fetchall()]

        if not available_tags:
            print("No available tags for date")
            return True, None #no error but nothing updated.

        # 2. Retrieve players (id, tag_in) sorted by place and then tag_in
        sql_select_players = """
            SELECT id
            FROM BCSS_Players
            WHERE date = %s AND tag_in IS NOT NULL
            ORDER BY place ASC, tag_in ASC
        """
        mycursor.execute(sql_select_players, (date_object,))
        players = mycursor.fetchall()

        # 3. Assign new tags and update tag_out
        if len(players) > len(available_tags):
            return False, "Not enough unique tag_in values to assign tag_out values"

        for i, (player_id,) in enumerate(players):
            new_tag = available_tags[i]
            sql_update = "UPDATE BCSS_Players SET tag_out = %s WHERE id = %s"
            val_update = (new_tag, player_id)
            mycursor.execute(sql_update, val_update)

        mydb.commit()
        print(mycursor.rowcount, "record(s) updated.")
        return True, None
    except mysql.connector.Error as err:
        print(f"Error updating tag_out: {err}")
        mydb.rollback()
        return False, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()


def assign_high_tag_after_player_leaves(date_str, player_id):
    mydb, error_message = connect_to_mysql()
    if error_message:
        return False, error_message

    try:
        date_object = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return False, "Invalid date format. Please use YYYY-MM-DD."

    mycursor = None
    try:
        mycursor = mydb.cursor()
        mycursor.execute(
            """
            SELECT tag_out
            FROM BCSS_Players
            WHERE date = %s AND id = %s
            """,
            (date_object, player_id),
        )
        target = mycursor.fetchone()
        if not target or target[0] is None:
            return False, "Only a player with an assigned tag can be marked as leaving early."

        old_tag = target[0]
        mycursor.execute(
            """
            SELECT MAX(tag_in)
            FROM BCSS_Players
            WHERE date = %s AND tag_in IS NOT NULL
            """,
            (date_object,),
        )
        highest_tag = mycursor.fetchone()[0]
        if highest_tag is None:
            return False, "No assigned tags were found for this round."

        mycursor.execute(
            """
            UPDATE BCSS_Players
            SET tag_out = tag_out - 1
            WHERE date = %s
              AND id <> %s
              AND tag_out IS NOT NULL
              AND tag_out > %s
              AND tag_out <= %s
            """,
            (date_object, player_id, old_tag, highest_tag),
        )
        mycursor.execute(
            """
            UPDATE BCSS_Players
            SET tag_out = %s
            WHERE date = %s AND id = %s
            """,
            (highest_tag, date_object, player_id),
        )
        mydb.commit()
        return True, None
    except mysql.connector.Error as err:
        mydb.rollback()
        return False, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def get_players_to_pay(current_date):
    mydb, error_message = connect_to_mysql()
    if error_message:
        return False, error_message

    try:
        mycursor = mydb.cursor()
        sql_select_tags = """
            SELECT id, place
            FROM BCSS_Players
            WHERE date = %s AND payout_in > 0
            ORDER BY tag_in ASC
        """
        try:
            date_object = dt.datetime.strptime(current_date, "%Y-%m-%d").date()
        except ValueError:
            return False, "Invalid date format. Please use ентитету-MM-DD."
        mycursor.execute(sql_select_tags, (date_object,))
        return mycursor.fetchall(), None
    except mysql.connector.Error as err:
        print(f"Error retrieving players: {err}")
        return None, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()

def pay_player(player_id: int, payout_value: float) -> tuple[bool, str]:
    mydb, error_message = connect_to_mysql()
    if error_message:
        return False, error_message

    try:
        mycursor = mydb.cursor()
        sql = """
                UPDATE BCSS_Players
                SET payout_dollars = %s
                WHERE id = %s
            """
        val = (payout_value, player_id)
        mycursor.execute(sql, val)
        mydb.commit()  # Important: Commit the changes to the database
        return True, None

    except mysql.connector.Error as err:
        print(f"Database error: {err}")
        return False, str(err)
    except Exception as e:
        print(f"An unexpected error occurred: {e}") #catch any other errors
        return False, str(e)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def wrap_up(current_date):
    mydb, error_message = connect_to_mysql()
    if error_message:
        return False, error_message

    try:
        mycursor = mydb.cursor(dictionary=True) # Important: Use dictionary cursor

        try:
            date_object = dt.datetime.strptime(current_date, "%Y-%m-%d").date()
        except ValueError:
            return None, "Invalid date format. Please use YYYY-MM-DD."

        sql = """
            SELECT id, name, tag_out, place, payout_dollars
            FROM BCSS_Players
            WHERE date = %s
            ORDER BY place ASC
        """
        mycursor.execute(sql, (date_object,))
        results = mycursor.fetchall()

        #insert new users into the BCSS_Individuals table
        user_list = [row['name'] for row in results]
        insert_users_into_individuals(user_list)

        return results, None

    except mysql.connector.Error as err:
        print(f"Database error: {err}")
        return None, str(err)
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        return None, str(e)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def get_ctp(date_str, ctp: int) -> tuple:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = """SELECT name, id FROM BCSS_CTPS
            WHERE date = %s AND ctp_number = %s
            ORDER BY id DESC"""

        # Convert the date string to a datetime.date object for proper comparison
        try:
            date_object = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return None, "Invalid date format. Please use YYYY-MM-DD."

        mycursor.execute(sql, (date_object, ctp))  # Use a tuple for parameter binding
        results = mycursor.fetchall()
        return results, None
    except mysql.connector.Error as err:
        print(f"Error retrieving players: {err}")
        return None, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()

def add_ctp(player: str, ctp: int, date_str: str) -> tuple:
    mydb, error_message = connect_to_mysql()
    if error_message:
        return False, error_message

    try:
        mycursor = mydb.cursor()
        sql = """
            INSERT INTO BCSS_CTPS (date, name, ctp_number)
            VALUES (%s, %s, %s)
        """
        val = (
            dt.datetime.strptime(date_str, "%Y-%m-%d").date(),
            player,
            ctp
        )
        mycursor.execute(sql, val)
        mydb.commit()
        return True, None

    except mysql.connector.Error as err:
        print(f"Database error: {err}")
        return False, str(err)
    except Exception as e:
        print(f"An unexpected error occurred: {e}") #catch any other errors
        return False, str(e)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def get_ctp_wrap(date_str) -> tuple:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = """SELECT name, ctp_number, id FROM BCSS_CTPS
            WHERE date = %s
            ORDER BY ctp_number ASC, id ASC"""

        # Convert the date string to a datetime.date object for proper comparison
        try:
            date_object = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return None, "Invalid date format. Please use YYYY-MM-DD."

        mycursor.execute(sql, (date_object,))  # Use a tuple for parameter binding
        results = mycursor.fetchall()
        return results, None
    except mysql.connector.Error as err:
        print(f"Error retrieving players: {err}")
        return None, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()


def get_tag_holders() -> list:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = """SELECT t1.name, t1.tag_out, t1.date, t1.id
                 FROM BCSS_Players t1
                 WHERE t1.tag_out IS NOT NULL
                 AND YEAR(t1.date) = YEAR(CURDATE())
                 ORDER BY t1.date DESC, t1.id DESC;"""

        mycursor.execute(sql)
        records = mycursor.fetchall()
        return select_current_tag_holders(records), None
    except mysql.connector.Error as err:
        return None, err



def get_tag_history(tag) -> list:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = """select name, tag_out, date from BCSS_Players
        WHERE tag_out = %s
        ORDER BY date DESC"""

        mycursor.execute(sql, (tag,))  # Use a tuple for parameter binding
        results = mycursor.fetchall()
        return results, None
    except mysql.connector.Error as err:
        return None, err


def get_player_history(player) -> list:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = """select name, tag_out, date from BCSS_Players
        WHERE name = %s AND YEAR(date) = YEAR(CURDATE())
        ORDER BY date DESC"""

        mycursor.execute(sql, (player,))  # Use a tuple for parameter binding
        results = mycursor.fetchall()
        return results, None
    except mysql.connector.Error as err:
        return None, err

def get_players_detailed(date_str) -> tuple:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor(dictionary=True)
        sql = "SELECT id, name, tag_in, payout_in, CTP1, CTP2, ace_pot FROM BCSS_Players WHERE date = %s"

        # Convert the date string to a datetime.date object for proper comparison
        try:
            date_object = dt.datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return None, "Invalid date format. Please use YYYY-MM-DD."

        mycursor.execute(sql, (date_object,))  # Use a tuple for parameter binding
        results = mycursor.fetchall()
        return results, None
    except mysql.connector.Error as err:
        print(f"Error retrieving players: {err}")
        return None, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()


def get_player_most_recent_tag(player_name: str) -> tuple:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = """SELECT tag_out
                 FROM BCSS_Players
                 WHERE name = %s AND tag_out IS NOT NULL
                 ORDER BY date DESC, id DESC
                 LIMIT 1"""
        mycursor.execute(sql, (player_name,))
        result = mycursor.fetchone()
        return (result[0] if result else None), None
    except mysql.connector.Error as err:
        return None, err
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()

def delete_player(id: int) -> None:
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = "DELETE FROM BCSS_Players WHERE id = %s"
        mycursor.execute(sql, (id,))
        mydb.commit()
    except mysql.connector.Error as err:
        print(f"Error retrieving players: {err}")
        return None, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()



def return_users_from_individuals() -> tuple:
    """Return unique player names ordered by most recent league activity."""
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message
    user_list = []

    try:
        mycursor = mydb.cursor()
        mycursor.execute("""
            SELECT i.individual_udisc_name
            FROM BCSS_Individuals i
            LEFT JOIN BCSS_Players p
                ON p.name = i.individual_udisc_name
            GROUP BY i.individual_udisc_name
            ORDER BY
                MAX(p.date) IS NULL ASC,
                MAX(p.date) DESC,
                i.individual_udisc_name ASC
        """)
        results = mycursor.fetchall()
        user_list = [row[0] for row in results]
        return user_list, None

    except mysql.connector.Error as err:
        error_msg = f"Database error occurred during user retrieval: {err}"
        print(error_msg)
        return [], error_msg

    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def get_tag_sale_years() -> tuple:
    """Return years with tag sales on or after the 2027 season start."""
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        mycursor.execute("""
            SELECT DISTINCT season_year
            FROM BCSS_Tag_Sales
            WHERE season_year >= 2027
            ORDER BY season_year DESC
        """)
        return [row[0] for row in mycursor.fetchall()], None
    except mysql.connector.Error as err:
        print(f"Error retrieving tag sale years: {err}")
        return None, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def get_tag_sales(year: int) -> tuple:
    """Return tag sales for one season, ordered by sale date and entry."""
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        mycursor.execute("""
            SELECT sale_date, buyer_name, tag_number
            FROM BCSS_Tag_Sales
            WHERE season_year = %s
            ORDER BY sale_date, id
        """, (year,))
        return mycursor.fetchall(), None
    except mysql.connector.Error as err:
        print(f"Error retrieving tag sales: {err}")
        return None, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def add_tag_sale(year: int, sale_date, buyer_name: str, tag_number: int) -> tuple:
    """Record the sale of one tag for a season."""
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        mycursor.execute("""
            INSERT INTO BCSS_Tag_Sales (season_year, sale_date, buyer_name, tag_number)
            VALUES (%s, %s, %s, %s)
        """, (year, sale_date, buyer_name, tag_number))
        mydb.commit()
        return True, None
    except mysql.connector.Error as err:
        print(f"Error recording tag sale: {err}")
        mydb.rollback()
        return False, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def get_sticker_summary() -> tuple:
    """Return sticker sales, reimbursements, and material-cost recovery balances."""
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, None, None, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        mycursor.execute("""
            SELECT sale_date, buyer_name, quantity, gross_amount,
                   material_recovery_amount, net_proceeds
            FROM BCSS_Sticker_Sales
            ORDER BY sale_date DESC, id DESC
        """)
        sales = mycursor.fetchall()
        mycursor.execute("""
            SELECT reimbursement_date, amount, paid_to, notes
            FROM BCSS_Sticker_Reimbursements
            ORDER BY reimbursement_date DESC, id DESC
        """)
        reimbursements = mycursor.fetchall()

        mycursor.execute("""
            SELECT
                COALESCE(SUM(gross_amount), 0),
                COALESCE(SUM(material_recovery_amount), 0),
                COALESCE(SUM(net_proceeds), 0)
            FROM BCSS_Sticker_Sales
        """)
        gross, recovery_collected, net_proceeds = mycursor.fetchone()
        mycursor.execute("""
            SELECT COALESCE(SUM(amount), 0)
            FROM BCSS_Sticker_Reimbursements
        """)
        reimbursed = mycursor.fetchone()[0]

        recovery_collected = Decimal(str(recovery_collected))
        reimbursed = Decimal(str(reimbursed))
        summary = {
            "gross_sales": Decimal(str(gross)),
            "recovery_collected": recovery_collected,
            "net_proceeds": Decimal(str(net_proceeds)),
            "reimbursed": reimbursed,
            "still_owed": max(STICKER_MATERIAL_COST - reimbursed, Decimal("0")),
            "available_for_reimbursement": max(
                recovery_collected - reimbursed,
                Decimal("0"),
            ),
        }
        return sales, reimbursements, summary, None
    except mysql.connector.Error as err:
        print(f"Error retrieving sticker sales: {err}")
        return None, None, None, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def add_sticker_sale(
    sale_date,
    buyer_name: str | None,
    quantity: int,
    gross_amount: Decimal,
) -> tuple:
    """Record a sticker sale and reserve up to $1 toward material cost."""
    if quantity <= 0:
        return False, "Sticker quantity must be positive."
    if not gross_amount.is_finite() or gross_amount <= 0:
        return False, "Gross amount must be greater than zero."
    try:
        rounded_amount = gross_amount.quantize(Decimal("0.01"))
    except InvalidOperation:
        return False, "Gross amount cannot have more than two decimal places."
    if gross_amount != rounded_amount:
        return False, "Gross amount cannot have more than two decimal places."

    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        mycursor.execute("""
            SELECT COALESCE(SUM(material_recovery_amount), 0)
            FROM BCSS_Sticker_Sales
            FOR UPDATE
        """)
        recovery_collected = Decimal(str(mycursor.fetchone()[0]))
        recovery_remaining = max(
            STICKER_MATERIAL_COST - recovery_collected,
            Decimal("0"),
        )
        material_recovery = min(Decimal("1.00"), recovery_remaining)
        net_proceeds = gross_amount - material_recovery

        mycursor.execute("""
            INSERT INTO BCSS_Sticker_Sales (
                sale_date, buyer_name, quantity, gross_amount,
                material_recovery_amount, net_proceeds
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            sale_date,
            buyer_name or None,
            quantity,
            gross_amount,
            material_recovery,
            net_proceeds,
        ))
        mydb.commit()
        return True, None
    except mysql.connector.Error as err:
        print(f"Error recording sticker sale: {err}")
        mydb.rollback()
        return False, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def add_sticker_reimbursement(
    reimbursement_date,
    amount: Decimal,
    paid_to: str,
    notes: str | None = None,
) -> tuple:
    """Record a payout to the owner using collected sticker material recovery."""
    if not paid_to:
        return False, "Enter who received the reimbursement."
    if not amount.is_finite() or amount <= 0:
        return False, "Reimbursement amount must be greater than zero."
    try:
        rounded_amount = amount.quantize(Decimal("0.01"))
    except InvalidOperation:
        return False, "Reimbursement amount cannot have more than two decimal places."
    if amount != rounded_amount:
        return False, "Reimbursement amount cannot have more than two decimal places."

    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        mycursor.execute("""
            SELECT COALESCE(SUM(material_recovery_amount), 0)
            FROM BCSS_Sticker_Sales
            FOR UPDATE
        """)
        recovery_collected = mycursor.fetchone()[0]
        mycursor.execute("""
            SELECT COALESCE(SUM(amount), 0)
            FROM BCSS_Sticker_Reimbursements
            FOR UPDATE
        """)
        reimbursed = mycursor.fetchone()[0]
        available = (
            Decimal(str(recovery_collected))
            - Decimal(str(reimbursed))
        )
        if amount > available:
            return False, "Reimbursement cannot exceed collected material recovery."

        mycursor.execute("""
            INSERT INTO BCSS_Sticker_Reimbursements (
                reimbursement_date, amount, paid_to, notes
            )
            VALUES (%s, %s, %s, %s)
        """, (reimbursement_date, amount, paid_to, notes or None))
        mydb.commit()
        return True, None
    except mysql.connector.Error as err:
        print(f"Error recording sticker reimbursement: {err}")
        mydb.rollback()
        return False, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def get_ace_pot_summary() -> tuple:
    """Return the carry-forward ace pot balance and its transaction history."""
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return None, None, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        mycursor.execute("""
            SELECT COALESCE(SUM(
                CASE
                    WHEN transaction_type = 'cash_out' THEN -amount
                    ELSE amount
                END
            ), 0)
            FROM BCSS_Ace_Pot_Transactions
        """)
        balance = mycursor.fetchone()[0]
        mycursor.execute("""
            SELECT transaction_date, transaction_type, amount, player_name
            FROM BCSS_Ace_Pot_Transactions
            ORDER BY id DESC
        """)
        return balance, mycursor.fetchall(), None
    except mysql.connector.Error as err:
        print(f"Error retrieving ace pot transactions: {err}")
        return None, None, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def add_ace_pot_transaction(
    transaction_date,
    transaction_type: str,
    amount: Decimal,
    player_name: str | None = None,
) -> tuple:
    """Record a positive addition or cash-out, preventing withdrawals over balance."""
    if transaction_type not in {"addition", "cash_out"}:
        return False, "Invalid ace pot transaction type."
    if not amount.is_finite() or amount <= 0:
        return False, "Amount must be greater than zero."
    if amount > Decimal("99999999.99"):
        return False, "Amount exceeds the supported maximum."
    try:
        rounded_amount = amount.quantize(Decimal("0.01"))
    except InvalidOperation:
        return False, "Amount cannot have more than two decimal places."
    if amount != rounded_amount:
        return False, "Amount cannot have more than two decimal places."
    if transaction_type == "cash_out" and not player_name:
        return False, "A player name is required for a cash-out."

    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message

    mycursor = None
    try:
        mycursor = mydb.cursor()
        if transaction_type == "cash_out":
            mycursor.execute("""
                SELECT COALESCE(SUM(
                    CASE
                        WHEN transaction_type = 'cash_out' THEN -amount
                        ELSE amount
                    END
                ), 0)
                FROM BCSS_Ace_Pot_Transactions
            """)
            balance = mycursor.fetchone()[0]
            if amount > balance:
                return False, "Cash-out amount cannot exceed the current ace pot balance."

        mycursor.execute("""
            INSERT INTO BCSS_Ace_Pot_Transactions
                (transaction_date, transaction_type, amount, player_name)
            VALUES (%s, %s, %s, %s)
        """, (transaction_date, transaction_type, amount, player_name))
        mydb.commit()
        return True, None
    except mysql.connector.Error as err:
        print(f"Error recording ace pot transaction: {err}")
        mydb.rollback()
        return False, str(err)
    finally:
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()


def insert_users_into_individuals(users) -> tuple:
    """take returned values from udisc webscraping of user names and insert them into the
    BCSS_individuals table if they are not already present"""
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message
    INSERT_IGNORE_SQL = "INSERT IGNORE INTO BCSS_Individuals (individual_udisc_name) VALUES (%s)"

    try:
        mycursor = mydb.cursor()
        data_to_insert = [(user,) for user in users]
        mycursor.executemany(INSERT_IGNORE_SQL, data_to_insert)
        mydb.commit()
        return True, None #return success and no error

    except mysql.connector.Error as err:
        print(f"Error inserting player: {err}")
        mydb.rollback() #rollback on error
        return False, str(err)

    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()

def get_player_stats_by_tag(year, tag):
    mydb, error_message = connect_to_mysql()
    if error_message:
        print(f"Database connection issue: {error_message}")
        return False, error_message
    sql_query = """
        SELECT
            name,
            date,
            score,
            place
        FROM
            BCSS_Players
        WHERE
            tag_out = %s
            AND year(date) = %s
        ORDER BY
            date DESC;
    """
    # Use a tuple for the values to be substituted into the query
    # The date LIKE value needs the wildcard appended for the query
    data_to_pass = (tag, year)
    results = []

    try:
        # Use a dictionary cursor to get results as dictionaries
        mycursor = mydb.cursor(dictionary=True)
        mycursor.execute(sql_query, data_to_pass)
        results = mycursor.fetchall()

        # Return the data and no error
        return results, None

    except mysql.connector.Error as err:
        error_message = f"Error executing query: {err}"
        print(error_message)
        # Return False for data and the error message
        return False, error_message

    finally:
        # Close the cursor and connection if they exist
        if mycursor:
            mycursor.close()
        if mydb and mydb.is_connected():
            mydb.close()



def upsert_league_schedule(schedule_data: list) -> tuple:
    """
    Takes the list of dictionaries from the webscraper and inserts/updates
    the league_schedule table.
    Args: schedule_data: list of dicts [{'date': 'YYYY-MM-DD', 'link': 'url'}, ...]
    """
    mydb, error_message = connect_to_mysql()
    if error_message:
        return False, error_message

    try:
        mycursor = mydb.cursor()
        # Using ON DUPLICATE KEY UPDATE because event_date is the Primary Key
        sql = """
            INSERT INTO league_schedule (event_date, scoreboard_url)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE scoreboard_url = VALUES(scoreboard_url)
        """

        # Prepare the list of tuples for executemany
        data_to_insert = [(item['date'], item['link']) for item in schedule_data]

        mycursor.executemany(sql, data_to_insert)
        mydb.commit()
        print(f"Successfully processed {mycursor.rowcount} schedule records.")
        return True, None

    except mysql.connector.Error as err:
        print(f"Error updating schedule: {err}")
        mydb.rollback()
        return False, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()


def get_scoreboard_url(target_date: str = None) -> tuple:
    """
    Retrieves the scoreboard URL for a specific date.
    Defaults to today's date if none provided.
    """
    if target_date is None:
        target_date = dt.date.today().strftime("%Y-%m-%d")

    mydb, error_message = connect_to_mysql()
    if error_message:
        return None, error_message

    try:
        mycursor = mydb.cursor()
        sql = "SELECT scoreboard_url FROM league_schedule WHERE event_date = %s"

        mycursor.execute(sql, (target_date,))
        result = mycursor.fetchone()

        if result:
            return result[0], None
        else:
            return None, f"No event found for date: {target_date}"

    except mysql.connector.Error as err:
        return None, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()



def get_todays_player_handicaps() -> tuple:
    """
    Finds all players registered for today, retrieves their most recent
    score from the current calendar year (prior to today).
    If no previous round exists, returns 0.
    """
    mydb, error_message = connect_to_mysql()
    if error_message:
        return None, error_message

    today = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")

    # This query:
    # 1. Finds names of players registered today (t1).
    # 2. Left Joins with their most recent score strictly before today (t2).
    # 3. Uses COALESCE to treat missing previous scores as 54 (making the result 0).
    sql = """
        SELECT
            t1.name,
            (COALESCE(t2.score, 54) - 54) as adjusted_score
        FROM BCSS_Players t1
        LEFT JOIN BCSS_Players t2 ON t1.name = t2.name
          AND t2.date = (
              SELECT MAX(t3.date)
              FROM BCSS_Players t3
              WHERE t3.name = t1.name
              AND t3.date < %s
              AND YEAR(t3.date) = YEAR(CURDATE())
              AND t3.score IS NOT NULL
          )
        WHERE t1.date = %s
        ORDER BY t1.name ASC;
    """

    try:
        mycursor = mydb.cursor(dictionary=True)
        # We pass today twice: once for the subquery date limit and once for the registration filter
        mycursor.execute(sql, (today, today))
        results = mycursor.fetchall()

        return results, None

    except mysql.connector.Error as err:
        print(f"Error retrieving player handicaps: {err}")
        return None, str(err)
    finally:
        if mydb and mydb.is_connected():
            mycursor.close()
            mydb.close()