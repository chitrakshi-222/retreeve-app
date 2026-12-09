// src/appwrite/auth.js
// File name kept the same so no page needs changing.
// It now talks to our own Flask backend instead of Appwrite.
import { apiFetch } from "../api/client";

export class AuthService {
    async createAccount({ email, password, name }) {
        // The backend also logs the user in after sign-up.
        const data = await apiFetch("/api/auth/signup", {
            method: "POST",
            body: { email, password, name },
        });
        return data.user;
    }

    async login({ email, password }) {
        const data = await apiFetch("/api/auth/login", {
            method: "POST",
            body: { email, password },
        });
        return data.user;
    }

    async getCurrentUser() {
        try {
            const data = await apiFetch("/api/auth/me");
            return data.user;
        } catch (error) {
            // 401 just means "not logged in", which is normal.
            if (error.status !== 401) {
                console.log("Auth service :: getCurrentUser :: error", error);
            }
            return null;
        }
    }

    async logout() {
        try {
            await apiFetch("/api/auth/logout", { method: "POST" });
        } catch (error) {
            console.log("Auth service :: logout :: error", error);
        }
    }

    async updateAccount() {
        // Not used anywhere in the UI yet; will be added later if needed.
        throw new Error("Updating account details is not available yet.");
    }
}

const authService = new AuthService();
export default authService;
