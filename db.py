import datetime as dt
from decimal import Decimal, InvalidOperation
import os
from contextlib import contextmanager

from dotenv import load_dotenv
import pytz
from sqlalchemy import and_, case, create_engine, delete, extract, func, insert, select, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from bcss_models import (
    AcePotTransaction,
    CTP,
    Individual,
    LeagueSchedule,
    Player,
    StickerReimbursement,
    StickerSale,
    TagSale,
)
from tag_history import select_current_tag_holders


load_dotenv()

MOUNTAIN_TZ = pytz.timezone('America/Denver')
STICKER_MATERIAL_COST = Decimal("92.00")


def _database_url():
    return URL.create(
        'mysql+mysqlconnector',
        username=os.getenv('user'),
        password=os.getenv('password'),
        host=os.getenv('host'),
        database=os.getenv('database'),
    )


engine = None
SessionLocal = sessionmaker(expire_on_commit=False)


def _session_factory():
    global engine
    if engine is None:
        engine = create_engine(_database_url(), pool_pre_ping=True)
        SessionLocal.configure(bind=engine)
    return SessionLocal


@contextmanager
def session_scope():
    session = _session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def connect_to_mysql():
    """Compatibility alias for callers that need an SQLAlchemy session."""
    try:
        session = _session_factory()()
        session.connection()
        return session, None
    except SQLAlchemyError as err:
        return None, str(err)


def _date(value):
    if isinstance(value, dt.date):
        return value
    try:
        return dt.datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def add_player(player_data) -> tuple:
    try:
        with session_scope() as session:
            player = Player(**{
                'date': _date(player_data.get("date")),
                'name': player_data.get("name"),
                'tag_in': player_data.get("tag_in"),
                'tag_out': player_data.get("tag_out"),
                'payout_in': player_data.get("payout_in"),
                'CTP1': player_data.get("CTP1"),
                'CTP2': player_data.get("CTP2"),
                'ace_pot': player_data.get("ace_pot"),
                'place': player_data.get("place"),
                'payout_dollars': player_data.get("payout_dollars"),
            })
            session.add(player)
            session.flush()
            if player_data.get("ace_pot"):
                session.add(AcePotTransaction(
                    transaction_date=_date(player_data.get("date")),
                    transaction_type='contribution',
                    amount=Decimal("1.00"),
                    player_name=player_data.get("name"),
                ))
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def get_players(date_str) -> tuple:
    date_object = _date(date_str)
    if date_object is None:
        return None, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            rows = session.execute(
                select(Player.id, Player.name).where(Player.date == date_object)
            ).all()
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)


def get_player_for_tag_on_date(date_str, tag_number) -> tuple:
    date_object = _date(date_str)
    if date_object is None:
        return None, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            name = session.scalar(
                select(Player.name)
                .where(Player.date == date_object, Player.tag_in == tag_number)
                .limit(1)
            )
            return name, None
    except SQLAlchemyError as err:
        return None, str(err)


def update_player_place(player_updates):
    try:
        with session_scope() as session:
            for player in player_updates:
                player_id = player.get("id")
                player_place = player.get("place")
                if player_id is None or player_place is None:
                    return False, "Player data missing 'id' or 'place'."
                session.execute(
                    update(Player)
                    .where(Player.id == player_id)
                    .values(
                        place=player_place,
                        name=player.get("name"),
                        score=player.get("score"),
                    )
                )
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def update_tag_out(date_str):
    date_object = _date(date_str)
    if date_object is None:
        return False, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            available_tags = session.scalars(
                select(Player.tag_in)
                .where(Player.date == date_object, Player.tag_in.is_not(None))
                .distinct()
                .order_by(Player.tag_in)
            ).all()
            if not available_tags:
                return True, None
            players = session.scalars(
                select(Player.id)
                .where(Player.date == date_object, Player.tag_in.is_not(None))
                .order_by(Player.place.asc(), Player.tag_in.asc())
            ).all()
            if len(players) > len(available_tags):
                return False, "Not enough unique tag_in values to assign tag_out values"
            for player_id, tag_out in zip(players, available_tags):
                session.execute(
                    update(Player).where(Player.id == player_id).values(tag_out=tag_out)
                )
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def get_players_to_pay(current_date):
    date_object = _date(current_date)
    if date_object is None:
        return False, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            rows = session.execute(
                select(Player.id, Player.place)
                .where(Player.date == date_object, Player.payout_in > 0)
                .order_by(Player.tag_in)
            ).all()
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)


def pay_player(player_id: int, payout_value: float) -> tuple:
    try:
        with session_scope() as session:
            session.execute(
                update(Player)
                .where(Player.id == player_id)
                .values(payout_dollars=payout_value)
            )
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def wrap_up(current_date):
    date_object = _date(current_date)
    if date_object is None:
        return None, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            rows = session.execute(
                select(Player.name, Player.tag_out, Player.place, Player.payout_dollars)
                .where(Player.date == date_object)
                .order_by(Player.place.asc())
            ).mappings().all()
            insert_users_into_individuals([row['name'] for row in rows])
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)


def get_ctp(date_str, ctp: int) -> tuple:
    date_object = _date(date_str)
    if date_object is None:
        return None, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            rows = session.execute(
                select(CTP.name, CTP.id)
                .where(CTP.date == date_object, CTP.ctp_number == ctp)
                .order_by(CTP.id.desc())
            ).all()
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)


def add_ctp(player: str, ctp: int, date_str: str) -> tuple:
    date_object = _date(date_str)
    if date_object is None:
        return False, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            session.add(CTP(date=date_object, name=player, ctp_number=ctp))
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def get_ctp_wrap(date_str) -> tuple:
    date_object = _date(date_str)
    if date_object is None:
        return None, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            rows = session.execute(
                select(CTP.name, CTP.ctp_number, CTP.id)
                .where(CTP.date == date_object)
                .order_by(CTP.ctp_number.asc(), CTP.id.asc())
            ).all()
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)


def get_tag_holders() -> tuple:
    try:
        with session_scope() as session:
            current_year = dt.datetime.now(MOUNTAIN_TZ).year
            records = session.execute(
                select(Player.name, Player.tag_out, Player.date, Player.id)
                .where(
                    Player.tag_out.is_not(None),
                    extract('year', Player.date) == current_year,
                )
                .order_by(Player.date.desc(), Player.id.desc())
            ).all()
            return select_current_tag_holders(records), None
    except SQLAlchemyError as err:
        return None, err


def get_tag_history(tag) -> tuple:
    try:
        with session_scope() as session:
            rows = session.execute(
                select(Player.name, Player.tag_out, Player.date)
                .where(Player.tag_out == tag)
                .order_by(Player.date.desc())
            ).all()
            return rows, None
    except SQLAlchemyError as err:
        return None, err


def get_player_history(player) -> tuple:
    try:
        with session_scope() as session:
            current_year = dt.datetime.now(MOUNTAIN_TZ).year
            rows = session.execute(
                select(Player.name, Player.tag_out, Player.date)
                .where(
                    Player.name == player,
                    extract('year', Player.date) == current_year,
                )
                .order_by(Player.date.desc())
            ).all()
            return rows, None
    except SQLAlchemyError as err:
        return None, err


def get_players_detailed(date_str) -> tuple:
    date_object = _date(date_str)
    if date_object is None:
        return None, "Invalid date format. Please use YYYY-MM-DD."
    try:
        with session_scope() as session:
            rows = session.execute(
                select(
                    Player.id,
                    Player.name,
                    Player.tag_in,
                    Player.payout_in,
                    Player.CTP1,
                    Player.CTP2,
                    Player.ace_pot,
                ).where(Player.date == date_object)
            ).mappings().all()
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)


def get_player_most_recent_tag(player_name: str) -> tuple:
    try:
        with session_scope() as session:
            tag = session.scalar(
                select(Player.tag_out)
                .where(Player.name == player_name, Player.tag_out.is_not(None))
                .order_by(Player.date.desc(), Player.id.desc())
                .limit(1)
            )
            return tag, None
    except SQLAlchemyError as err:
        return None, err


def delete_player(id: int) -> tuple:
    try:
        with session_scope() as session:
            session.execute(delete(Player).where(Player.id == id))
            return None, None
    except SQLAlchemyError as err:
        return None, str(err)


def return_users_from_individuals() -> tuple:
    try:
        with session_scope() as session:
            rows = session.execute(
                select(Individual.individual_udisc_name)
                .outerjoin(
                    Player,
                    Player.name == Individual.individual_udisc_name,
                )
                .group_by(Individual.individual_udisc_name)
                .order_by(
                    func.max(Player.date).is_(None).asc(),
                    func.max(Player.date).desc(),
                    Individual.individual_udisc_name.asc(),
                )
            ).scalars().all()
            return rows, None
    except SQLAlchemyError as err:
        return [], str(err)


def get_tag_sale_years() -> tuple:
    try:
        with session_scope() as session:
            rows = session.execute(
                select(TagSale.season_year)
                .where(TagSale.season_year >= 2027)
                .distinct()
                .order_by(TagSale.season_year.desc())
            ).scalars().all()
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)


def get_tag_sales(year: int) -> tuple:
    try:
        with session_scope() as session:
            rows = session.execute(
                select(TagSale.sale_date, TagSale.buyer_name, TagSale.tag_number)
                .where(TagSale.season_year == year)
                .order_by(TagSale.sale_date, TagSale.id)
            ).all()
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)


def add_tag_sale(year: int, sale_date, buyer_name: str, tag_number: int) -> tuple:
    try:
        with session_scope() as session:
            session.add(TagSale(
                season_year=year,
                sale_date=sale_date,
                buyer_name=buyer_name,
                tag_number=tag_number,
            ))
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def get_sticker_summary() -> tuple:
    try:
        with session_scope() as session:
            sales = session.execute(
                select(
                    StickerSale.sale_date,
                    StickerSale.buyer_name,
                    StickerSale.quantity,
                    StickerSale.gross_amount,
                    StickerSale.material_recovery_amount,
                    StickerSale.net_proceeds,
                ).order_by(StickerSale.sale_date.desc(), StickerSale.id.desc())
            ).all()
            reimbursements = session.execute(
                select(
                    StickerReimbursement.reimbursement_date,
                    StickerReimbursement.amount,
                    StickerReimbursement.paid_to,
                    StickerReimbursement.notes,
                ).order_by(
                    StickerReimbursement.reimbursement_date.desc(),
                    StickerReimbursement.id.desc(),
                )
            ).all()
            gross, recovery, net = session.execute(
                select(
                    func.coalesce(func.sum(StickerSale.gross_amount), 0),
                    func.coalesce(func.sum(StickerSale.material_recovery_amount), 0),
                    func.coalesce(func.sum(StickerSale.net_proceeds), 0),
                )
            ).one()
            reimbursed = session.scalar(
                select(func.coalesce(func.sum(StickerReimbursement.amount), 0))
            )
            summary = {
                "gross_sales": Decimal(str(gross)),
                "recovery_collected": Decimal(str(recovery)),
                "net_proceeds": Decimal(str(net)),
                "reimbursed": Decimal(str(reimbursed)),
                "still_owed": max(
                    STICKER_MATERIAL_COST - Decimal(str(reimbursed)), Decimal("0")
                ),
                "available_for_reimbursement": max(
                    Decimal(str(recovery)) - Decimal(str(reimbursed)), Decimal("0")
                ),
            }
            return sales, reimbursements, summary, None
    except SQLAlchemyError as err:
        return None, None, None, str(err)


def add_sticker_sale(sale_date, buyer_name, quantity, gross_amount) -> tuple:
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
    try:
        with session_scope() as session:
            recovery_collected = session.scalar(
                select(func.coalesce(func.sum(StickerSale.material_recovery_amount), 0))
                .with_for_update()
            )
            recovery_remaining = max(
                STICKER_MATERIAL_COST - Decimal(str(recovery_collected)), Decimal("0")
            )
            material_recovery = min(Decimal("1.00"), recovery_remaining)
            session.add(StickerSale(
                sale_date=_date(sale_date),
                buyer_name=buyer_name or None,
                quantity=quantity,
                gross_amount=gross_amount,
                material_recovery_amount=material_recovery,
                net_proceeds=gross_amount - material_recovery,
            ))
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def add_sticker_reimbursement(reimbursement_date, amount, paid_to, notes=None) -> tuple:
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
    try:
        with session_scope() as session:
            recovery = session.scalar(
                select(func.coalesce(func.sum(StickerSale.material_recovery_amount), 0))
                .with_for_update()
            )
            reimbursed = session.scalar(
                select(func.coalesce(func.sum(StickerReimbursement.amount), 0))
                .with_for_update()
            )
            available = Decimal(str(recovery)) - Decimal(str(reimbursed))
            if amount > available:
                return False, "Reimbursement cannot exceed collected material recovery."
            session.add(StickerReimbursement(
                reimbursement_date=_date(reimbursement_date),
                amount=amount,
                paid_to=paid_to,
                notes=notes or None,
            ))
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def get_ace_pot_summary() -> tuple:
    try:
        with session_scope() as session:
            balance = session.scalar(select(func.coalesce(func.sum(
                case(
                    (AcePotTransaction.transaction_type == 'cash_out',
                     -AcePotTransaction.amount),
                    else_=AcePotTransaction.amount,
                )
            ), 0)))
            rows = session.execute(
                select(
                    AcePotTransaction.transaction_date,
                    AcePotTransaction.transaction_type,
                    AcePotTransaction.amount,
                    AcePotTransaction.player_name,
                ).order_by(AcePotTransaction.id.desc())
            ).all()
            return balance, rows, None
    except SQLAlchemyError as err:
        return None, None, str(err)


def add_ace_pot_transaction(transaction_date, transaction_type, amount, player_name=None) -> tuple:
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
    try:
        with session_scope() as session:
            if transaction_type == "cash_out":
                balance = session.scalar(select(func.coalesce(func.sum(
                    case(
                        (AcePotTransaction.transaction_type == 'cash_out',
                         -AcePotTransaction.amount),
                        else_=AcePotTransaction.amount,
                    )
                ), 0)))
                if amount > balance:
                    return False, "Cash-out amount cannot exceed the current ace pot balance."
            session.add(AcePotTransaction(
                transaction_date=_date(transaction_date),
                transaction_type=transaction_type,
                amount=amount,
                player_name=player_name,
            ))
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def insert_users_into_individuals(users) -> tuple:
    try:
        with session_scope() as session:
            for user in users:
                if session.get(Individual, user) is None:
                    session.add(Individual(individual_udisc_name=user))
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def get_player_stats_by_tag(year, tag):
    try:
        with session_scope() as session:
            rows = session.execute(
                select(Player.name, Player.date, Player.score, Player.place)
                .where(Player.tag_out == tag, extract('year', Player.date) == year)
                .order_by(Player.date.desc())
            ).mappings().all()
            return rows, None
    except SQLAlchemyError as err:
        return False, str(err)


def upsert_league_schedule(schedule_data: list) -> tuple:
    try:
        with session_scope() as session:
            for item in schedule_data:
                statement = (
                    insert(LeagueSchedule)
                    .values(
                        event_date=_date(item['date']),
                        scoreboard_url=item['link'],
                    )
                    .on_duplicate_key_update(
                        scoreboard_url=item['link'],
                    )
                )
                session.execute(statement)
            return True, None
    except SQLAlchemyError as err:
        return False, str(err)


def get_scoreboard_url(target_date: str = None) -> tuple:
    if target_date is None:
        target_date = dt.date.today().strftime("%Y-%m-%d")
    try:
        with session_scope() as session:
            url = session.scalar(
                select(LeagueSchedule.scoreboard_url)
                .where(LeagueSchedule.event_date == target_date)
            )
            if url:
                return url, None
            return None, f"No event found for date: {target_date}"
    except SQLAlchemyError as err:
        return None, str(err)


def get_todays_player_handicaps() -> tuple:
    today = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")
    current_year = dt.datetime.now(MOUNTAIN_TZ).year
    try:
        with session_scope() as session:
            prior = Player.__table__.alias('prior')
            prior_date = (
                select(func.max(prior.c.date))
                .where(
                    prior.c.name == Player.name,
                    prior.c.date < today,
                    extract('year', prior.c.date) == current_year,
                    prior.c.score.is_not(None),
                )
                .scalar_subquery()
            )
            prior_player = Player.__table__.alias('prior_player')
            rows = session.execute(
                select(
                    Player.name,
                    (func.coalesce(prior_player.c.score, 54) - 54).label(
                        'adjusted_score'
                    ),
                )
                .outerjoin(
                    prior_player,
                    and_(
                        prior_player.c.name == Player.name,
                        prior_player.c.date == prior_date,
                    ),
                )
                .where(Player.date == today)
                .order_by(Player.name.asc())
            ).mappings().all()
            return rows, None
    except SQLAlchemyError as err:
        return None, str(err)
