import { useState, useEffect, useCallback } from 'react';
import api from '../services/api';
import { useAuth } from '../contexts/AuthContext';

/**
 * Hook to manage unread message count for both Admin and Client users.
 * Performs a lightweight polling every 10 minutes, and allows manual refresh.
 */
export function useUnreadCount() {
    const { user, currentCompany } = useAuth();
    const [unreadCount, setUnreadCount] = useState<number>(0);
    const [loading, setLoading] = useState<boolean>(false);

    const companyId = currentCompany?.id;
    const userRole = user?.role;

    const fetchUnreadCount = useCallback(async () => {
        // If not authenticated, or if client doesn't have a selected company
        if (!userRole) return;
        if (userRole === 'client' && !companyId) return;

        setLoading(true);
        try {
            const endpoint =
                userRole === 'admin'
                    ? '/messages/admin/unread-count'
                    : `/messages/${companyId}/unread-count`;
            const response = await api.get(endpoint);
            setUnreadCount(response.data.unread_count || 0);
        } catch (error) {
            console.error("Failed to fetch unread count:", error);
        } finally {
            setLoading(false);
        }
    }, [userRole, companyId]);

    useEffect(() => {
        if (!userRole) return;
        if (userRole === 'client' && !companyId) return;

        let isActive = true;

        const pollUnreadCount = async () => {
            try {
                const endpoint =
                    userRole === 'admin'
                        ? '/messages/admin/unread-count'
                        : `/messages/${companyId}/unread-count`;
                const response = await api.get(endpoint);
                if (isActive) {
                    setUnreadCount(response.data.unread_count || 0);
                }
            } catch (error) {
                console.error("Failed to fetch unread count:", error);
            }
        };

        void pollUnreadCount();

        // 10 minutes interval (10 * 60 * 1000)
        const intervalId = setInterval(() => {
            void pollUnreadCount();
        }, 600000);

        return () => {
            isActive = false;
            clearInterval(intervalId);
        };
    }, [userRole, companyId]);

    return {
        unreadCount,
        loading,
        fetchUnreadCount,
    };
}
