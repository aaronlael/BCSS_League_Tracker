from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import Date, Integer, Numeric, String


class Base(DeclarativeBase):
    pass


class Player(Base):
    __tablename__ = 'BCSS_Players'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[object] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    tag_in: Mapped[int | None] = mapped_column(Integer)
    tag_out: Mapped[int | None] = mapped_column(Integer)
    payout_in: Mapped[int] = mapped_column(Integer, nullable=False)
    CTP1: Mapped[int] = mapped_column(Integer, nullable=False)
    CTP2: Mapped[int] = mapped_column(Integer, nullable=False)
    ace_pot: Mapped[int] = mapped_column(Integer, nullable=False)
    place: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[int | None] = mapped_column(Integer)
    payout_dollars: Mapped[object | None] = mapped_column(Numeric(10, 2))


class CTP(Base):
    __tablename__ = 'BCSS_CTPS'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[object] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    ctp_number: Mapped[int] = mapped_column(Integer, nullable=False)


class Individual(Base):
    __tablename__ = 'BCSS_Individuals'

    individual_udisc_name: Mapped[str] = mapped_column(
        String(255), primary_key=True
    )


class TagSale(Base):
    __tablename__ = 'BCSS_Tag_Sales'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    season_year: Mapped[int] = mapped_column(Integer, nullable=False)
    sale_date: Mapped[object] = mapped_column(Date, nullable=False)
    buyer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    tag_number: Mapped[int] = mapped_column(Integer, nullable=False)


class AcePotTransaction(Base):
    __tablename__ = 'BCSS_Ace_Pot_Transactions'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_date: Mapped[object] = mapped_column(Date, nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[object] = mapped_column(Numeric(10, 2), nullable=False)
    player_name: Mapped[str | None] = mapped_column(String(255))


class StickerSale(Base):
    __tablename__ = 'BCSS_Sticker_Sales'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_date: Mapped[object] = mapped_column(Date, nullable=False)
    buyer_name: Mapped[str | None] = mapped_column(String(255))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    gross_amount: Mapped[object] = mapped_column(Numeric(10, 2), nullable=False)
    material_recovery_amount: Mapped[object] = mapped_column(
        Numeric(10, 2), nullable=False
    )
    net_proceeds: Mapped[object] = mapped_column(Numeric(10, 2), nullable=False)


class StickerReimbursement(Base):
    __tablename__ = 'BCSS_Sticker_Reimbursements'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reimbursement_date: Mapped[object] = mapped_column(Date, nullable=False)
    amount: Mapped[object] = mapped_column(Numeric(10, 2), nullable=False)
    paid_to: Mapped[str] = mapped_column(String(255), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255))


class LeagueSchedule(Base):
    __tablename__ = 'league_schedule'

    event_date: Mapped[object] = mapped_column(Date, primary_key=True)
    scoreboard_url: Mapped[str] = mapped_column(String(2048), nullable=False)
