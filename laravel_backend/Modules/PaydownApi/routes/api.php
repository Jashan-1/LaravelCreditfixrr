<?php

use Illuminate\Support\Facades\Route;
use Modules\PaydownApi\Http\Controllers\PaydownApiController;

Route::middleware(['auth:sanctum'])->prefix('v1')->group(function () {
    Route::apiResource('paydownapis', PaydownApiController::class)->names('paydownapi');
});
