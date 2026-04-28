<?php

use Illuminate\Support\Facades\Route;
use Modules\FlaggingApi\Http\Controllers\FlaggingApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('flaggingapis', FlaggingApiController::class)->names('flaggingapi');
});
