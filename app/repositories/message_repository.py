"""
Repositório de Mensagens.
Isola a lógica de acesso à base de dados para a entidade Message.
Herda de BaseRepository para garantir suporte a Soft Delete automaticamente.
"""
from sqlalchemy.orm import Session
from sqlalchemy.exc import DatabaseError
from typing import List

from app.repositories.base_repository import BaseRepository
from app.models.message_model import Message
from app.schemas.message_schemas import MessageCreate

class MessageRepository(BaseRepository[Message]):
    # Define qual modelo esta classe manipula para o BaseRepository
    model = Message
    
    @classmethod
    def create(cls, db: Session, company_id: str, sender_id: str, message_in: MessageCreate) -> Message:
        """Cria uma nova mensagem ou ticket no banco de dados."""
        try:
            # Usamos cls.model em vez de chamar Message diretamente
            new_message = cls.model(
                company_id=company_id,
                sender_id=sender_id,
                content=message_in.content,
                message_type=message_in.message_type,
                subject=message_in.subject,
                related_document_id=message_in.related_document_id,
                attachment_path=message_in.attachment_path,
                parent_id=message_in.parent_id
            )
            db.add(new_message)
            db.commit()
            db.refresh(new_message)
            return new_message
        except DatabaseError as e:
            db.rollback()
            raise e

    @classmethod
    def create_bulk(cls, db: Session, messages: List[Message]) -> List[Message]:
        """Cria várias mensagens em um único lote (bulk insert) para evitar N+1/DoS."""
        try:
            db.add_all(messages)
            db.commit()
            return messages
        except DatabaseError as e:
            db.rollback()
            raise e

    @classmethod
    def get_by_company(cls, db: Session, company_id: str):
        """Busca o histórico de mensagens ativas de uma empresa."""
        try:
            # Substituído db.query por get_active_query para ignorar mensagens deletadas
            return cls.get_active_query(db).filter(
                cls.model.company_id == company_id
            ).order_by(cls.model.created_at.asc()).all()
        except DatabaseError as e:
            raise e

    @classmethod
    def mark_as_read(cls, db: Session, message_id: str) -> Message:
        """Marca uma mensagem como lida."""
        try:
            # Reutiliza a inteligência do BaseRepository (que já checa o Soft Delete)
            message = cls.get_by_id(db, message_id)
            if message:
                message.is_read = True
                db.commit()
                db.refresh(message)
            return message
        except DatabaseError as e:
            db.rollback()
            raise e

    @classmethod
    def resolve_ticket(cls, db: Session, message_id: str) -> Message:
        """Fecha um ticket ou pendência."""
        try:
            # Reutiliza o get_by_id herdado
            message = cls.get_by_id(db, message_id)
            if message:
                message.is_resolved = True
                db.commit()
                db.refresh(message)
            return message
        except DatabaseError as e:
            db.rollback()
            raise e
        
    @classmethod
    def get_all_tickets_admin(cls, db: Session):
        """Busca todos os tickets ativos para a visão do Administrador."""
        try:
            # Traz todos os chats e pendências, blindado pelo Soft Delete
            return cls.get_active_query(db).filter(
                cls.model.message_type != "system"
            ).order_by(cls.model.created_at.desc()).all()
        except DatabaseError as e:
            raise e

    @classmethod
    def get_admin_unread_count(cls, db: Session) -> int:
        """Retorna a quantidade de tickets (chats) abertos com respostas novas não lidas pelo admin."""
        try:
            from app.models.user_model import UserRole
            from app.models.user_model import User
            return cls.get_active_query(db).join(User, cls.model.sender_id == User.id).filter(
                cls.model.is_read.is_(False),
                User.role == UserRole.CLIENT.value,
                cls.model.message_type != "system"
            ).count()
        except DatabaseError as e:
            raise e

    @classmethod
    def get_client_unread_count(cls, db: Session, company_id: str) -> int:
        """Retorna a quantidade de alertas do sistema e respostas do Admin não lidas pelo cliente."""
        try:
            from app.models.user_model import UserRole
            from app.models.user_model import User
            from sqlalchemy import or_
            return cls.get_active_query(db).outerjoin(User, cls.model.sender_id == User.id).filter(
                cls.model.company_id == company_id,
                cls.model.is_read.is_(False),
                or_(
                    cls.model.message_type == "system",
                    User.role == UserRole.ADMIN.value
                )
            ).count()
        except DatabaseError as e:
            raise e

    @classmethod
    def can_user_mark_message_as_read(cls, message: Message, is_admin: bool) -> bool:
        """
        Regra compartilhada de destinatário:
        - ADMIN só pode confirmar leitura de mensagens enviadas por CLIENT (não sistema).
        - CLIENT só pode confirmar leitura de mensagens enviadas por ADMIN ou alertas do sistema.
        """
        from app.models.user_model import UserRole

        if is_admin:
            return bool(
                message.sender
                and message.sender.role == UserRole.CLIENT.value
                and message.message_type != "system"
            )
        return bool(
            (message.sender and message.sender.role == UserRole.ADMIN.value)
            or message.message_type == "system"
        )

    @classmethod
    def mark_ticket_thread_as_read(cls, db: Session, ticket_id: str, is_admin: bool):
        """Marca como lidas as mensagens de um ticket, dependendo do leitor."""
        try:
            import datetime

            thread = cls.get_active_query(db).filter(
                (cls.model.id == ticket_id) | (cls.model.parent_id == ticket_id)
            ).all()

            for msg in thread:
                if not msg.is_read and cls.can_user_mark_message_as_read(msg, is_admin=is_admin):
                    msg.is_read = True
                    msg.read_at = datetime.datetime.now(datetime.timezone.utc)

            db.commit()
        except DatabaseError as e:
            db.rollback()
            raise e