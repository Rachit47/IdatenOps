import { apiRequest } from "@/lib/api/httpClient";
import type {
  AcceptInvitationRequest,
  AuthenticatedActor,
  DealershipRegisterRequest,
  DealershipRegisterResponse,
  InvitationRequest,
  InvitationResponse,
  LoginRequest,
  LoginResponse,
  PasswordResetConfirmRequest,
  PasswordResetRequest,
  TokenPair,
  UserPublicProfile,
} from "@/types/auth";

export const authenticationApi = {
  login(payload: LoginRequest): Promise<LoginResponse> {
    return apiRequest<LoginResponse>("/api/v1/auth/login", {
      method: "POST",
      body: payload,
      skipAuth: true,
      skipRefresh: true,
    });
  },

  refresh(refreshToken: string): Promise<TokenPair> {
    return apiRequest<TokenPair>("/api/v1/auth/refresh", {
      method: "POST",
      body: { refresh_token: refreshToken },
      skipAuth: true,
      skipRefresh: true,
    });
  },

  logout(refreshToken: string): Promise<{ revoked: boolean }> {
    return apiRequest<{ revoked: boolean }>("/api/v1/auth/logout", {
      method: "POST",
      body: { refresh_token: refreshToken },
      skipAuth: true,
      skipRefresh: true,
    });
  },

  getCurrentActor(): Promise<AuthenticatedActor> {
    return apiRequest<AuthenticatedActor>("/api/v1/auth/me");
  },

  registerDealership(
    payload: DealershipRegisterRequest,
  ): Promise<DealershipRegisterResponse> {
    return apiRequest<DealershipRegisterResponse>("/api/v1/dealerships/register", {
      method: "POST",
      body: payload,
      skipAuth: true,
      skipRefresh: true,
    });
  },

  createInvitation(payload: InvitationRequest): Promise<InvitationResponse> {
    return apiRequest<InvitationResponse>("/api/v1/auth/invitations", {
      method: "POST",
      body: payload,
    });
  },

  acceptInvitation(payload: AcceptInvitationRequest): Promise<UserPublicProfile> {
    return apiRequest<UserPublicProfile>("/api/v1/auth/invitations/accept", {
      method: "POST",
      body: payload,
      skipAuth: true,
      skipRefresh: true,
    });
  },

  requestPasswordReset(
    payload: PasswordResetRequest,
  ): Promise<{ message: string }> {
    return apiRequest<{ message: string }>("/api/v1/auth/password-reset/request", {
      method: "POST",
      body: payload,
      skipAuth: true,
      skipRefresh: true,
    });
  },

  confirmPasswordReset(
    payload: PasswordResetConfirmRequest,
  ): Promise<{ password_reset: boolean }> {
    return apiRequest<{ password_reset: boolean }>(
      "/api/v1/auth/password-reset/confirm",
      {
        method: "POST",
        body: payload,
        skipAuth: true,
        skipRefresh: true,
      },
    );
  },

  updateUserActiveStatus(
    userId: number,
    isActive: boolean,
  ): Promise<{ user_id: number; is_active: boolean }> {
    return apiRequest<{ user_id: number; is_active: boolean }>(
      `/api/v1/auth/users/${userId}/status`,
      {
        method: "PATCH",
        body: { is_active: isActive },
      },
    );
  },
};
